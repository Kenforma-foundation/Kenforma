# TJ-T4 — loft guide curves, continuity, automatic vertex correspondence

PHASE 1 spec only. No product code in this PR. Hash impact: adding `guides` to `_REFERENCE_KEYS` changes the hash of every guided feature (and of any kind that stores a `guides` param). Moving a guide 1 µm changes the loft digest and the part hash. Unguided identity lofts stay byte-identical to main. `GEOMETRY_HASH_VERSION` stays 1. The branch includes `main` `96c3e86` (merged, no rewrite). The loft, hash, propagation, and viewport citations below were rechecked on that tree.

Owners for the implementation hunks: Kernel (`kenforma/part/`, `kenforma/geometry/hashing.py`, face-name rule in `kenforma/geometry/_propagation.py`) and OCC (`kenforma/export/step.py`, including `_make_pipe_shell`, added by T4, T6 extends). UI owns the palette, the loft dialog, and the viewport notice. GPU drawing is follow-up T2. Planner owns this note. T3 owns the profile-correspondence helper in `kenforma/sketch/` (see row 6). This unit imports `deterministic_start_point`, `centroid_shift`, and `section_winding` from that module and does not implement them. T3 #2643's head is `2c06badb` (code identical to `a507ef53`), not `cf9ee621`. The contract below is that helper. Quoted `kenforma/` code is from `a507ef53`.

## Fold table

| Fold | Parent | What changed |
|---|---|---|
| 0 | — | Initial spec, head `e7838642`. One guide path: spine-as-guide for every section type. Smoothing failure described as 8.0.1 C1 + degree 5. Nearest start was absolute 3D distance to the previous start. Item 7 left unequal-count and shifted-start solids unhashed. |
| 1 | `e7838642` (replayed as `a82c7ec4` on `f0789307`) | OCC review 5326301672 and Kernel's item 7 ruling. Spine-as-guide is polygons only, and it is a CorrectedFrenet sweep. All-circle sections use `BRepFill_ContactOnBorder`. Pre-check, post-check, and `Build()` wrapped. Degree floors pinned by `OCC.VERSION` major.minor, never the literal `7.9.3`. Correspondence uses each section's centroid. `corr:auto1` when correspondence is non-identity. `GEOMETRY_HASH_VERSION` stays 1. |
| 2 | `a82c7ec4` (content reviewed was `d37fa699`) | Kernel RC issuecomment-5847370296 and OCC RC 5326382536, plus the Planner ruling that T3 owns spline-section correspondence. Arc-guide blade pins CorrectedFrenet (718.459190, 6 faces). Pre-check `≤ 1e-4` and post-check `≤ 0.05`, with both sides tested; post-check capped at 4 samples per circle section. Smoothing tests cover only behaviour both wraps share; `parametrisation` with `smooth=True` is a `ValueError`. Angles use `atan2`. Restart is the half-step / quarter-step band. Identity means no wire change. One OCC-free classifier in `kenforma/geometry/loft_correspondence.py`. Lateral rename hash `eacc0ca2…` → `fd19116b…`. Exact refusal sentences. T1 identity test. T7 stays unguided. Pipe helper is `_make_pipe_shell` in `kenforma/export/step.py`, owned by T6. |
| 3 | `16473ac6` | OCC notes, OCCT 7.9 and 8.0.1, identical. Circle path keeps `Add(False, False)`; `WithCorrection` does not move the cone (4052.668753), the arc-rail reducer (161446.884209), or the kinked rail. Polygon path stays `Add(False, False)`: correction moves the polyline blade to 817.76 and the arc blade to 981.27, and pulls sections 0.39–0.92 mm off the guide and 1.1–2.0 mm off the vertices. `with_correction` on `_make_pipe_shell` is required and has no default; T4 passes `False` on both paths. The four circle-section samples include ±90° from the tilt axis. A tilted reducer bottom is flagged by the post-check (0.85–12.38 mm). A tilted cone start is refused at `Build`. |
| 4 | `8ed8323c` | T3 owns the one OCC-free profile-correspondence helper in `kenforma/sketch/profile_correspondence.py`. T4 imports `deterministic_start_point` and `centroid_shift` and stacks on T3. `kenforma/geometry/loft_correspondence.py` is not added. `corr:auto1` stays the loft hash line on top of those calls. |
| 5 | `c74035e8` | T3 #2643 at `cf9ee621` matches the import. `deterministic_start_point` returns coordinates, not an index. Arguments are `VertexLoop` or a vertex sequence, `CircleProfile`, or `EllipseProfile`. A `centroid_shift` tie inside the gate is `CorrespondenceError('ambiguous index')`, a `ValueError`. `step.py` maps it; `hashing.py` catches it. The hash outcome of that catch, and the other `CorrespondenceError` messages, are fold 6, restated at fold 7 against `a507ef53`. `circle_point` and `ellipse_point` stay internal. |
| 6 | `40ebcc03`, merged with `main` `96c3e86` | Written against Kernel re-review issuecomment-5849040859 (that comment is Kernel's RC, not a Lead ruling; the citation is withdrawn in the Lead rulings section). The centroid reference is the previous section after its own reverse and restart, projected on that reference's canonical Newell plane, with `1e-9` rad slack on the quarter-pitch gate. Fold 6 named the winding owner `profile_winding`. Start-point candidates tie at `tol = 1e-9 ×` the loop's bbox diagonal and break on the lowest authored index. Coordinates are not rounded and do not move a wire. Circle and ellipse seams do not move. A registered feature still contributes its line to `part_geometry_hash`. Authoring keeps refusing closed splines and mixed line+spline loops until OCC's B-spline exporter PR. OCC's follow-up refuses a loft that contributed no solid. T5 #2642 calls `refuse_spline_on_wrap` after T3 merges. |
| 7 | `2c06badb` (code identical to `a507ef53`) on T3, this note | Kernel re-review issuecomment-5849238383 (B1–B4, R1, N1–N5). T3's head is `2c06badb` (code identical to `a507ef53`). The helper text quoted below is `a507ef53`. `section_winding(section, reference) -> (aligned, bool)` replaces `profile_winding`. Undefined winding raises `CorrespondenceError('winding is not defined')`; `hashing.py` catches that and does not raise `FeatureBuildError`. The start point folds −π to +π and scores arc length with the largest radius. T3's tests are `test_start_point_is_stable_under_coordinate_noise` and `test_candidates_exactly_tol_apart_tie_on_authored_index`. |
| 8 | this head, Round 3 | `guides` is a `_REFERENCE_KEYS` entry: adding or moving a guide changes the loft digest and the part hash. Hash pins name fixture `eq`/`Box` vs Kernel p5 `sqg`. Guide tolerances are the spec's absolute limits: pre-check 1e-4 mm, post-check 0.05 mm. Pre-check exercises exactly 1e-4 mm with ε, plus a clearly-inside 0.99e-4 mm case. Post-check measures the shell. One guide, flattened; runner/nesting smuggling refused. `_make_pipe_shell` is added by T4, T6 extends; `MakeSolid` is checked. Original T1 TE ellipses measure 179.795241 mm³ on main and head (spec 70.26 was not this fixture). Original two-section height is 20 mm / 3821.367 on both trees. Evaluate() lock pins: polyline blade 867.856730 (10 faces), arc blade 718.459190 (6 faces), arc-rail reducer 161446.884209 under 3 s. Earlier OCC-probed construction figures (867.013934 / 703.754467 / 161446.998711) were not this path. Guided polygon = sweep, 3+ circles = kinked centre polyline: known limitations, pinned. |
| 9 | #2887 / PR #2911 | Mixed spline/polygon is no longer refused. Unguided mixed sections use `_piecewise_closed_bspline_wire` (one clamped cubic edge per Catmull `bezier_spans` span, shared vertices). Guided mixed uses the same wires on the polygon CorrectedFrenet pipe. Spline-only lofts with unequal node counts stay refused. Every loft is gated once at `_apply_feature` by `_require_loft_result_valid`: one `BRepCheck_Analyzer`, `BRep_Tool.IsClosed` on every shell (no stored `Closed()` short-circuit), signed GProp volume `> 0`, and a non-reversed orientation. `_loft_positive_orientation` flips a ThruSections solid whose signed mass is already negative (the 0/45/90 Bend) before that gate; `shape.Reversed()` of a positive solid is still refused. A 3-tuple `_points_si` is refused on every point. |

## Survey (what already ships)

`Part.loft` is `kenforma/part/__init__.py:2969-3043`. Signature: `loft(*sketches, name=None, guides=None)`. It stores `params['sketches']` and, only when guides were passed, `params['guides']`. There is no `smooth`, continuity, max-degree, or parametrisation argument.

Profiles go through `_require_profile` (`:3428-3498`): polyline, circle, ellipse, or closed lines. A curve-only or arc-only section is `ValueError`. Guides go through `_require_path` (`:3500-3531`): line, polyline, or arc. A circle or ellipse guide is refused. An empty guide is refused. Closed splines and mixed line+spline loops stay refused here until OCC's B-spline exporter PR lands (row 6).

The OCC build is `kenforma/export/step.py:4066-4143`. It constructs `BRepOffsetAPI_ThruSections(True, ruled)` with `ruled = len(wires) == 2 and not guides` (`:4116-4119`) and `CheckCompatibility(False)` (`:4119`). Guide attachment is `:4031-4064`: it looks up `AddGuide`, `SetGuide`, `AddRail` and raises `FeatureBuildError` when none is callable. The message does not name the pythonocc version.

`tests/test_loft_guides_sweep_spine.py` is 25/25 on pythonocc 7.9 (`OCC.VERSION` `7.9.0`) and on 8.0.1 before this unit's test edits. The occ refusal branch is `test_a_guide_changes_the_solid_or_is_refused` (`:597-616`). The export twin is `test_guided_loft_export_writes_or_refuses` (`:665-678`), which branches on `_thru_sections_guide_callable` the same way. The source pin is `test_the_evaluator_adds_guides_and_a_spine` (`:270-281`): `def _thru_sections_attach_guides(`, `def _thru_sections_guide_callable(`, `_THRU_SECTIONS_GUIDE_ATTRS`, and the absence of `maker.AddGuide(`. The module docstring (`:8-11`) says this project's pythonocc has no guide-curve method and that `guides=` is refused at evaluate.

Face names (`kenforma/geometry/_propagation.py:1256-1280`, `_loft_n_sides` `:1322-1343`): `.start`, `.end`, and `side_i` when every section is a polygon with the same vertex count, otherwise `.lateral`.

The viewport (`kenforma/ui/gl/compiler.py:1491-1508`) returns without emitting a seed when `guides` is set (`:1506-1508`), and it only draws a 2-section XY loft of circles or axis-aligned rectangles. A skipped solid seed becomes the 100 mm box when it is the only solid (`compiler.py:99-101`). There is no loft row in `PALETTE_COMMANDS` (`kenforma/ui/primary_chrome.py:359`). `LoftDialog` (`kenforma/ui/loft_dialog.py`) shows section and guide names and does not edit them.

Feature hashes (`kenforma/geometry/hashing.py`, `_feature_digest`) fold every stored parameter key. `GEOMETRY_HASH_VERSION` is 1. `_REFERENCE_KEYS` is `sketch`, `feature`, `features`, `bodies`, `sketch_start`, `sketch_end`, and `guides`. `sketches` is not in that set, so a loft digest sees section names as bare parameter text, not as geometry. A guide name is a reference: moving the rail 1 µm changes the loft digest and the part hash. Keys that are absent do not move the digest. A line that is absent on existing parts, the same way `rollback|<index>` is absent when the bar is up, does not bump that version. The only example loft on this tree is `examples/eccentric_reducer.kenforma` (two circles, no guides).

Matrix rows this unit moves:

- `docs/competitive-feature-matrix.md:59` — Loft with guides / centerline (Partial; STEP refuse when ThruSections has no guide API).
- `docs/competitive-feature-matrix.md:90` — Loft (shipped; STEP probe-or-refuse on guides).

## Probe

Both wraps were executed. Fold 0 used conda-forge pythonocc-core 7.9.3 (`OCC.VERSION` `7.9.0`, occt 7.9.3) and pythonocc-core 8.0.1 (`OCC.VERSION` `8.0.1`). OCC reviews 5326301672 and 5326382536 re-ran the same two wraps; every number below is the same on both unless a version is named. Distances are mm, volumes mm³. `OCC.VERSION` is the only version string the interpreter exposes. `importlib.metadata` has no distribution for `pythonocc-core` or `occt`. Assertions key on major.minor (`7.9`, which is what the 7.9.3 conda build reports as `7.9.0`, and `8.0`) or on whether the maker is done. They never compare to the literal `7.9.3`.

### Classes present on both versions

`BRepOffsetAPI_ThruSections` has `AddWire`, `AddVertex`, `CheckCompatibility`, `SetSmoothing`, `UseSmoothing`, `SetMaxDegree`, `MaxDegree`, `SetParType`, `ParType`, `SetContinuity`, `Continuity`, `SetCriteriumWeight`, `CriteriumWeight`. It does not have `AddGuide`, `SetGuide`, or `AddRail` (`AttributeError`).

`BRepOffsetAPI_MakePipeShell` has `Add`, `SetMode`, `Build`, `MakeSolid`. `SetMode` includes Frenet (`bool`), and an auxiliary spine `(TopoDS_Wire, bool CurvilinearEquivalence, BRepFill_TypeOfContact)`. Contact enums: `BRepFill_NoContact`, `BRepFill_Contact`, `BRepFill_ContactOnBorder`. An explicit `SetMode(False)` is CorrectedFrenet and is the same solid as leaving the frame unset (OCC R3). T6's circle sweep does not use that frame: it stays `SetMode(True)`. No caller in this unit depends on OCC's default.

`GeomFill_Gordon` is on 8.0.1 only and is not a path. `BRepFill_Generator` has no guide argument. `SetCriteriumWeight` stays unexposed. `parametrisation='chord'` is OCC's default `ParType`: storing that key moves the hash and does not move the solid, so the kernel omits it the way it omits other defaults. Under `SetSmoothing`, `ParType` is ignored: F0 with `smooth=True` and centripetal is 8869.7903, the same solid as `smooth=True` alone. The kernel refuses that combination (row 8) so a requested parametrisation is not dropped silently.

### Guides (fold 1; fold 0's single path is withdrawn)

`ContactOnBorder` fails for polygon sections (OCC P1, P3): straight or bowed centreline, polyline or arc guide, `CurvilinearEquivalence` true or false, `Add(False,False)` / `(True,False)` / `(True,True)`. `IsDone False` when equivalence is true; `Standard_ConstructionError` when it is false. `CurvilinearEquivalence=False` raises that construction error for the circle path as well. A guide parallel to the spine fails.

`ContactOnBorder` works for circles. Spine through the section centres, `SetMode(guide, True, BRepFill_ContactOnBorder)`, `Add(wire, False, False)`:

| Case | Volume | Guide to solid |
|---|---|---|
| Circle r=5, cone guide r=5→r=8 over height 30 | 4052.669 (analytic frustum 4052.654; OCC re-check 4052.668753 / 4052.655) | 7.1e-13 at 21 samples; 4.5e-6 at 201 |
| Circle r=5, bowed arc guide | 3809.109 | 1.8e-13 |
| Existing reducer, **arc** rail through the kink's three points (r 1 in → 0.5 in over 2 in) | 161446.884209 (unguided 60061.727) | 2.8e-12 at 21 samples; 1.35e-3 at 201. Sections ≤ 3.3e-13 |
| Same reducer, the test's **kinked** rail | 134560.2155 | **0.318** (fails the 0.05 mm post-check) |

`WithCorrection=True` on this circle path matches `Add(wire, False, False)` on both wraps: cone 4052.668753, arc-rail reducer 161446.884209, kinked rail still 134560.2155 with the guide 0.318 mm off. The call stays `Add(wire, False, False)`.

The 21-sample figures are the post-check. The 201-sample gap on the arc rail is 1.35e-3, so the 0.05 mm post-check is not tightened below about 1e-2.

Spine-as-guide (`Add(circle, False, False)`, rail as spine) is not the circle path. On the kinked reducer it leaves the rail 14.37 mm off the solid (volume 85278.02, top circle 11.36 mm off). On the arc rail it is `BRepCheck_Analyzer` valid with volume **−52.60** and the rail 2.67 mm off. CorrectedFrenet, Frenet, and DiscreteTrihedron agree within 0.003 mm³ on that failed path. `IsDone` does not catch a miss.

Under `ContactOnBorder`, a guide offset by δ is carried onto the solid at about 1.6δ (1e-4 → 1.6e-4; 1e-3 → 1.6e-3). The 0.05 mm post-check only fires around δ ≥ 0.03. The 1e-4 mm pre-check is the gate for small misses. On the polygon blade, a guide shifted by δ builds the identical solid with the guide δ off, again until the pre-check refuses it. A 1 mm miss still builds if nothing checks.

Spine-as-guide does build polygon sections, and it is a sweep: the whole profile rides the guide, not a loft that pulls one edge. A polyline guide cannot tell trihedrons apart. Kernel, both wraps: a 3-section blade with a polyline guide is 781.9229 in all six modes (default, Frenet, CorrectedFrenet, discrete, fixed `gp_Ax2`, binormal), 10 faces, every input section within 5.6e-15. The 2-section bowed polyline is 764.1897 in every mode. Only an arc guide moves: 3-section arc guide, default / Frenet / CorrectedFrenet 782.7269 (mid section 1.86e-5 off), fixed 783.1240, binormal 783.3750. Bowed blade: CorrectedFrenet 590.9690, fixed 764.9737.

Pinned blade (OCC P1), the row 1 lock: root rectangle (±5, ±2) at z=0; tip that rectangle rotated 25° and scaled 0.72 at z=30; guide through the +x+y corners, bowed +6 in Y at z=15.

- Unguided ruled: 868.3766.
- Polyline guide: valid, 10 faces, volume 867.856730. Guide within 2.0e-15; section vertices within 5.3e-15. Explicit `SetMode(False)` matches the unset frame.
- Arc guide, CorrectedFrenet: valid, **6 faces**, volume **718.459190**. Guide within 3.9e-6. This is below the unguided loft. At z=15 the pipe spans y ∈ [3.579, 8.413]; the unguided loft spans [−2.413, 2.413]. The midpoint of the non-guide corner's generator is 5.514 outside the pipe.
- `Add(wire, False, True)` is not the polygon path. The authored sections are not perpendicular to the guide. On both wraps that flag moves the polyline blade from 867.856730 to 817.76 and the arc blade from 718.459190 to 981.27. The sections sit 0.39–0.92 mm off the guide and 1.1–2.0 mm off the authored vertices.
- Fold 0's volume 928.562938 is not reproducible. The pinned blade replaces it.
- A 3-section blade polyline pipe sits 1.323 mm off the smooth unguided loft surface. The palette and the dialog say "swept along the guide" for a polygon guide.

Three or more circle sections, centres collinear, arc guide through the three rims: volume 4006.639. The middle `Add` is ignored (same solid as the ends alone). The middle section lands within 3.3e-3 (8.7e-3 with a polyline guide). The spine for non-collinear centres is defined in row 1. It is not a fitted curve.

### Smoothing

Two sections, `ruled=False` plus `SetSmoothing`, match the ruled solid. OCC: a rectangle against the same rectangle rotated 30° is volume 5732.0508 both ways.

Three sections, fold 0 fixture F0, both versions: root (±10, ±4) at z=0, middle (±16, ±8) at z=12, tip the root rotated 35° and scaled 0.6 at z=25. `ruled=True` volume 6921.6477; `ruled=False` volume 8869.7903; `Approx_Centripetal` with smoothing unset volume 8790.8038 (delta 78.99). `SetSmoothing` alone moves that volume by about 5e-6. `smooth=True` plus centripetal stays 8869.7903, so the > 1 mm³ test runs with `smooth` unset.

Degree floor under `SetSmoothing` (OCC P5; F1 is 20×10, then 30×15 at z=15, then 20×10 rotated 30° at z=30; default `smooth=True` volume 10690.7933 on both versions). Recorded so the shared tests below can be read against it. The version-specific rows are not row-closing tests (Kernel item 3):

- On `8.0`: `SetSmoothing(True)` with `max_degree` 3, 4, or 5 is `IsDone False` for C0, C1, and C2. Degrees 6, 7, and 8 are done (F1 10690.7933, F2 10803.8568, F3 12685.4761). Changing `pres3d` or `SetCriteriumWeight` does not rescue degree 5.
- On both `7.9` and `8.0`: C1 + degree 6 + `SetSmoothing` is done. C2 with degree 3 or 4 is `IsDone False`. C1 + degree 5 **without** `SetSmoothing` builds. Default `smooth=True` with no degree builds F0 (8869.7903), F1 (10690.7933), and the pinned arc-guide blade (the blade is the pipe path and does not call `SetSmoothing`).
- On `7.9` only, not a required test: C0 + degree 3 builds and moves F1 from 10690.79 to 9384.38. C1 + degree 5 with `SetSmoothing` builds. On `8.0` that degree-5 call is not done.

### Correspondence

Square 10 at z=0 to square 8 at z=12, both versions:

| Case | `CheckCompatibility(False)` | `CheckCompatibility(True)` |
|---|---|---|
| Matched start and winding | 976 | 976 |
| Start cycled one vertex | 656 (valid, twisted) | 976 |
| Winding reversed | 144 (valid) | 976 |
| Reversed and cycled | 144 | 976 |

Pinned unequal-count fixture (fold 0, both versions). Triangle `(0,0,0), (10,0,0), (5,8,0)`. Quad `(0,0,15), (10,0,15), (10,8,15), (0,8,15)`. `CheckCompatibility(False)`: volume 739.473684, BRepCheck invalid. `CheckCompatibility(True)`: volume 903.547075, 9 faces, BRepCheck valid.

Circle r=8 at z=0 to square `(5,-5,20), (5,5,20), (-5,5,20), (-5,-5,20)`. `False`: volume 1370.042497, invalid. `True`: volume 2967.416936, valid.

Absolute 3D nearest-vertex twists an off-centre loft. Square 10 centred at the origin; square 2 centred at `(8, -8)` at z=12; authored order already matched. Volume 496 with either `CheckCompatibility` flag. Nearest vertex to `(5, 5, 0)` is `(7, -7)`, and restarting there exports 416. Each section's own centroid does not. That loft is identity: no reverse, no restart, no unequal count.

Angle is `atan2(|u × v|, u · v)` on the centroid-relative in-plane vectors, not `acos`. On the cycled inch duct, `acos` reports the aligned vertex at 1.49e-8 rad, so a 1e-9 rad restart never fires and the hash stays main's `74e30029…`. `atan2` reports that vertex as exact.

Fold 1's "line up within 1e-9 rad" rule only restarts similar sections. OCC K-fixtures, `CheckCompatibility(False)`, rectangles:

| Case | Authored error | Best vertex | 1e-9 rule | Band rule | Twisted | Matched |
|---|---|---|---|---|---|---|
| K3: 20×10 → 16×8, cycled | 126.87° | 0.00° | restart | restart | — | 1952 |
| K5: 20×10 → 16×6, cycled | 132.88° | 6.01° | keeps | restart | 1184 | 1744 |
| K6: K5 cycled twice | 173.99° | 6.01° | keeps | restart | 624 | 1744 |
| K9: 20×10 rotated 0.5°, cycled | 127.37° | 0.50° | keeps | restart | 1591.27 | (not pinned) |

Half a vertex step on a 4-gon is 45°. A quarter step is 22.5°. K5's best vertex at 6.01° is inside the quarter step; the authored start at 132.88° is outside the half step. The band restarts and exports 1744, not 1184.

Deliberate twists on square-10 → square-8, start index still the image of the root start. Thresholds use the vertex count: half a step is 45°, a quarter step is 22.5°. 45° is exactly half a step, so it is not greater than half and stays 882.27. 46° has best vertex 44°, which is outside the quarter step, so it keeps volume **878.2907** (the −44° solid is 886.19). 60° has best vertex 30°, also outside the quarter step, so it keeps volume 816.00 (fold 0 measured the restart solid at 933.13; Kernel did not re-derive that restart). 90° is an index cycle: best vertex 0°, restart, volume 976. Neither 45.000001° nor 44.999999° flips the start. Those two square twists keep main's hash because no wire change is applied. A 4-point blade whose authored start is 60° off and whose nearest vertex is 15.82° off does restart: 60° is greater than 45° and 15.82° is within 22.5°. Kernel saw that blade keep its wire only under the 1e-9 rad rule. Under this band a restart is applied, so the loft is not identity and the token is appended.

For an n-gon, a deliberate twist at or past (3/4)·pitch cannot be told from a cycled start. On a square that angle is 67.5°: authored error exceeds half a pitch and the opposite vertex is within a quarter pitch, so the band restarts. The helper's gate, copied from `centroid_shift` at `a507ef53` (the same comparison as `cf9ee621`), is `best − π/(2n) < 1e-9`. Row 6 is that contract.

## Row closes when

1. **One guide, two paths, and the guide is on the solid.** Exactly one open guide (line, line chain, polyline, or arc). A polygon guided loft is a sweep of the whole profile. The dialog and the palette say that, not "lofted along the guide".
   - **Every section a circle.** Spine is the polyline through the section centres in section order. Collinear centres make that polyline a straight spine. Three or more non-collinear centres keep that same polyline; this unit does not fit a curve through the centres. A kink that leaves the guide more than 0.05 mm off the solid takes the post-check refusal, the same way the kinked reducer does. `BRepOffsetAPI_MakePipeShell.SetMode(guide, True, BRepFill_ContactOnBorder)`, `Add(wire, False, False)`, built by `_make_pipe_shell` with `with_correction=False`. `CurvilinearEquivalence` stays true. `WithCorrection=True` does not move this solid (cone 4052.668753, arc-rail reducer 161446.884209, kinked rail unchanged) and is still not the call. With three or more circles the middle `Add` does not independently constrain the solid (collinear rims, arc guide: volume 4006.639, same solid as the ends, middle section within 3.3e-3). Occ test `test_circle_guide_cone`, both wraps: circle r=5, cone guide r=5→r=8 over height 30, volume within 0.05 of 4052.669 (analytic frustum 4052.654), 21 guide samples within 0.05 mm (measured 7.1e-13). The reducer success fixture is an **arc** rail through `(1, 0)`, `(1.5, 1)`, `(0.5, 2)` inches on the XZ sketch: volume within 0.05 of 161446.884209, which is greater than the unguided 60061.727, rail within 0.05 mm at the 21 samples (measured 2.8e-12). The 14.37 mm miss is the withdrawn spine-as-guide construction on the kinked rail, not this fixture.
   - **Every section a vertex polygon.** The guide is the spine. Call `SetMode(False)` (CorrectedFrenet). Do not leave the frame to OCC's default, and do not call `SetMode(True)`. This is a sweep: the volume may fall below the unguided loft. `with_correction` is `False`. The sections are not perpendicular to the guide, so correction is not a harmless default: `Add(wire, False, True)` moves the polyline blade to 817.76 and the arc blade to 981.27, and leaves the sections 0.39–0.92 mm off the guide and 1.1–2.0 mm off the vertices. Occ test `test_polyline_guide_blade` is the regression against that switch. It pins volume within 0.01 of 867.856730, 10 faces, the guide within 0.05 mm, and every section vertex within 0.05 mm. A call with correction fails those pins. Occ test `test_arc_guide_blade_locks_corrected_frenet`: volume within 0.01 of **718.459190**, **6 faces**, guide within 0.05 mm, and every section vertex within 0.05 mm. That arc volume is what locks CorrectedFrenet together with `with_correction=False`. A polyline guide is not the trihedron lock: every trihedron shares its volume when correction is off.
   - **Mixed spline/polygon (fold 9 / #2887).** Not refused. The spline section is a piecewise closed B-spline (`_piecewise_closed_bspline_wire`): one open degree-3 edge per Catmull span, vertices shared at the corresponded nodes. The polygon keeps its C0 corners. Unguided mixed uses `BRepOffsetAPI_ThruSections` with `CheckCompatibility(True)`. Guided mixed uses the polygon CorrectedFrenet pipe (`_make_pipe_shell`, `SetMode(False)`) and **builds** on 8.0.1: same 1456.0 mm³, 6 faces, guide-to-solid 0 mm (`test_mixed_guided_loft_is_pinned`). The 12→10 KR-B fixture is 1456.0 mm³, 6 faces, above the 1213.3 mm³ square-frustum bound. The old single-edge periodic wire (`_closed_bspline_wire`) plus `CheckCompatibility(False)` is the invalid 704.148148 mm³ NURBS-converted solid and is refused by the gate. Spline-only lofts whose sections have unequal node counts stay refused (`test_unequal_count_spline_loft_is_refused`). An ellipse guide, an all-spline guide, and mixed circle+polygon on a guide stay refused as before.
   - **Anything else** (an ellipse, or a mix that is not spline/polygon): `FeatureBuildError` containing `loft guide` and the section kind. No third algorithm. Spline-only sections on a guide (CorrectedFrenet) are this refusal, not a silent pipe (`test_spline_guide_is_refused`). Mixed circle+polygon on a guide is `mixed` (`test_mixed_circle_polygon_guide_is_refused`).
   - **Known limitations (pinned).** A guided polygon loft is a sweep of the whole profile along the guide (`test_guided_polygon_loft_is_a_sweep`). Three or more circle sections keep the centre polyline; this unit does not fit a smooth spine. Occ test `test_three_circle_guide_uses_kinked_centre_polyline` raises the maker-not-done sentence: `'{name}': loft was not done (pythonocc {OCC.VERSION}, smoothing=None, continuity=None, max_degree=None, guide='rail'; RuntimeError: BRepOffsetAPI_MakePipeShell was not done).` Unguided winding reorder is the T3 `section_winding` reverse, applied before `AddWire`; it is not a guided-path change.
   - **Before `Build`.** Authoring tolerance is the absolute 1e-4 mm. Compared with `gap > 1e-4 × (1 + 1e-9)` so a constructed distance of exactly 1e-4 mm, or 1.00000000001e-4 mm of float noise, passes. Every section has a vertex at distance `≤ 1e-4` mm from the guide, or, for a circle, a point of the circle within 1e-4 mm. The guide's ends lie on the first and last sections within 1e-4 mm. A distance greater than 1e-4 mm raises the pre-check sentence below. A guide 1 mm off takes this path. `IsDone` is not the test: without this check that shift still builds a valid solid. Occ tests `test_guide_precheck_passes_at_limit` (distance exactly 1e-4 mm does not raise), `test_guide_precheck_passes_clearly_inside` (0.99e-4 mm does not raise), `test_guide_precheck_passes_at_limit_plus_float_noise`, and `test_guide_does_not_touch_precheck` (1.1e-4 mm, and a 1 mm miss, raise the sentence).
   - **After `Build`.** Export gate is the absolute 0.05 mm, compared with the same epsilon, and the volume is **> 0**. Distance is to the solid's **shell / lateral faces**, not the solid volume: a guide that runs inside the solid is distance 0 to the solid and must still fail (`test_guide_inside_the_solid_is_refused`). Not tightened below about 1e-2: 201 samples of the arc rail already sit 1.35e-3 mm off, and the cone sits 4.5e-6 mm off. Sample the guide at **21** stations. On the circle path, sample **4 points per section**, or compare the cap edges with the section circles. The four points are the section circle's intersections with the tilt axis and with the in-plane direction perpendicular to it. The tilt axis is the intersection of the authored section plane and the plane through the section centre perpendicular to the spine. The two points at ±90° from the tilt axis are required. A sample set that omits them lets a tilt through. A tilted circle does not collapse the pipe. A tilted cone start is refused at `Build` and takes the maker-not-done path. A tilted reducer bottom builds with the tilt ignored; the authored section then sits 0.85–12.38 mm off the solid. Occ test `test_tilted_reducer_bottom_postcheck` raises the post-check distance sentence and does not export. Under `Add(False, False)` an untilted section is the cap (≤ 3.3e-13 on the cone and the arc-rail reducer), so a dense section-curve sample is not the check: 82 such samples cost 11.6–19.8 s. The budget for one guided loft's distance check is **under 3 s** on the arc-rail reducer (21 guide samples measured 2.0–2.6 s; the planar blade is ~60 ms). The reducer test must not grow by ~20 s. On a polygon path, also test every section vertex against the solid (those vertices are the 0.05 mm check in the blade tests). A guide sample or a checked vertex farther than 0.05 mm, or a volume that is not positive, raises the post-check sentence and the solid is not exported. This catches the kinked reducer under `ContactOnBorder` (guide 0.318 mm). The kinked `reducer(guides=True)` fixture therefore raises, and the arc-rail reducer is the success fixture for `test_a_guide_changes_the_solid_or_is_refused`. Occ test `test_loft_guide_postcheck`: a measured max of 0.05 mm does not raise; a measured max above 0.05 mm raises the distance sentence; a non-positive volume raises the volume sentence.
   - **`Build()` exceptions.** pythonocc raises `RuntimeError` for `Standard_Failure`. That, `IsDone False`, and any other exception from `Build` or `MakeSolid`, becomes the maker-not-done sentence. Not a substituted solid.

2. **A wrap with no guide path refuses by name.** If `BRepOffsetAPI_MakePipeShell` cannot be constructed and `BRepOffsetAPI_ThruSections` has no callable `AddGuide`, evaluation raises `FeatureBuildError` containing the feature name, `OCC.VERSION`, `BRepOffsetAPI_MakePipeShell`, and `AddGuide`. Occ test hides those symbols. The real guided loft in (1) must not raise on the `7.9` or `8.0` wraps. The test does not look for the string `7.9.3`.

3. **A second guide is not dropped.** Two or more guides raise in `Part.loft`, before the feature is registered and before either path in (1) runs. The count is known from `guides=` and needs no shape, so the check is kernel, not `step.py`. Plain test `test_two_guides_refused` (no OCC). The sentence is quoted below.

4. **A smooth (non-ruled) 2-section loft can be requested.** `smooth=True` passes `ruled=False` to `BRepOffsetAPI_ThruSections` instead of `ruled = (len == 2 and not guides)`. Occ test: two sections, no guides, positive volume, and the volume matches the ruled solid within `1e-4` relative (rectangle vs the same rectangle rotated 30°, 5732.0508 both ways). The geometrically non-ruled 2-section surface is the guided path in (1). On a guided loft, `smooth=True` is stored and does not call `SetSmoothing`; the solid is the pipe.

5. **Smoothing controls, with the degree floor pinned on behaviour both wraps share.** Optional `continuity` (`C0`/`C1`/`C2` → `GeomAbs_C0`/`C1`/`C2`), `max_degree` (positive int), `parametrisation` (`iso`/`chord`/`centripetal`). `smooth=True` also calls `SetSmoothing(True)` on an unguided loft. Keys are stored only when set. `chord` is omitted even if passed, because it is OCC's default `ParType`. `parametrisation` together with `smooth=True` is the row 8 `ValueError` and never reaches OCC. If the maker is not done, the maker-not-done sentence is raised and no other solid is substituted. Tests, both wraps, no branch on a version-specific failure:
   - `test_centripetal_moves_f0`: `parametrisation='centripetal'` with `smooth` unset changes F0 by more than **1 mm³** (8790.8038 vs 8869.7903, delta 78.99).
   - `test_default_smooth_builds`: `smooth=True`, no degree, builds F0 (8869.7903), F1 (10690.7933), and the pinned arc-guide blade (718.459190, 6 faces).
   - `test_c1_degree_6_builds`: C1 + degree 6 + `SetSmoothing` builds (F1 10690.7933).
   - `test_c2_degree_4_not_done`: C2 + degree 4 raises the maker-not-done sentence.
   The `8.0` "C1 + degree 5 raises" case and the `7.9` "that call builds" case are probe record only.

6. **Mismatched sections correspond; a deliberate twist stays when the band says so.** T3 (#2643) owns the one OCC-free profile-correspondence helper, `kenforma/sketch/profile_correspondence.py`. T3's head is `2c06badb` (code identical to `a507ef53`). The text this row copies is `a507ef53`, not `cf9ee621`. It covers the deterministic start point (independent of creation order), the centroid shift, winding, and circles and ellipses. T4 imports it and stacks on T3. T4 does not add `kenforma/geometry/loft_correspondence.py`, does not define `classify_loft_sections`, and does not write or copy start-point, centroid-shift, or winding code. `hashing.py` and `step.py` both call the same three functions. Sections are world coordinates via the sketch plane (`kenforma/export/step.py`: XY `(x, y, offset)`, XZ `(x, offset, y)`, YZ `(offset, x, y)`). Sketch-local 2D is not compared across sections that sit on different planes.

   **Helper input units.** The helper reads SI metres. `a507ef53` sets `_PLANE_LEAVE_M = 1e-9` and its `section_winding` docstring says "Coordinates are SI metres" and "either loop leaves its Newell plane by more than `1e-9` m (`1e-6` mm)". `DESIGN.md` normalises every authored length to SI metres at the DSL boundary, so a file that declares inches still stores metres. The row 7 duct is authored in inches: `tests/test_loft_builds.py` `duct` builds `Part(units=UnitSystem(length=inch, angle=degree), ...)` and writes polylines such as `(0 * inch, 0 * inch)`, `(2 * inch, 0 * inch)`. Callers pass the stored metre coordinates, not those inch literals. Passing the inch numbers into the `1e-9` m plane check would apply the tolerance to the wrong length.

   - `deterministic_start_point(profile) -> tuple[float, ...]` — coordinates of length 2 or 3, not a vertex index. `profile` is a `VertexLoop` or a sequence of vertices (a polygon, including a spline node list), a `CircleProfile(centre, normal, radius)`, or an `EllipseProfile(centre, normal, major, minor, rotation)`. A bare `(centre, normal, radius)` tuple is not a circle. A sketch is not a profile. Creation order is not an argument.
   - `centroid_shift(section, reference) -> int | None` — the restart index into `section`, or `None` to keep the authored start. The return is that index, not a record. `section` and `reference` are vertex sequences.
   - `section_winding(section, reference) -> tuple[tuple[tuple[float, ...], ...], bool]` — the single winding owner. T3 owns this function in `kenforma/sketch/profile_correspondence.py` at `a507ef53`. There is no `profile_winding`. `hashing.py` and `step.py` call `section_winding` and do not compute a Newell dot themselves. The return is `(aligned, did_reverse)`. `did_reverse` is `True` when the helper has already reversed. It is `False` when the authored order is kept. The function does not return `None`.

   T4 does not import `circle_point` or `ellipse_point`. Those are the helper's internal `t = 0` parametrisation. At `a507ef53`, `cyclic_shift_to_centroid_seam` lives in `profile_correspondence.py` as the roll that calls `centroid_shift`. It does not reverse winding. `section_winding` owns the reverse. `kenforma/sketch/_catmull.py` keeps a wrapper of the same name that thin-calls that roll and returns a NumPy array. The wrapper does not wind. The restart index still comes from `centroid_shift`. `_catmull.py` does not keep a second winding test or a second band. T4 does not call `_catmull` and does not copy either function. The helper imports no OCC. The bullets below copy `a507ef53`. `centroid_shift`'s reference plane and `_ERROR_TIE_RAD = 1e-9` are the same text Kernel checked at `cf9ee621` and are unchanged at `a507ef53`.

   `a507ef53` `profile_correspondence.py`, the roll and the `_catmull` wrapper:

```python
def cyclic_shift_to_centroid_seam(section, reference):
    """Roll ``section`` by :func:`centroid_shift`.

    One implementation. ``kenforma.sketch._catmull`` calls this and
    only wraps the result as an array. This does not reverse winding;
    :func:`section_winding` owns that. ``None`` from
    :func:`centroid_shift` keeps the authored start. For a spline the
    seam is ``points[0]``, rebuilt on the same ``k/n`` knots.
    """
    sec = [tuple(float(coord) for coord in point) for point in section]
    ref = [tuple(float(coord) for coord in point) for point in reference]
    if not sec or not ref:
        return sec
    index = centroid_shift(sec, ref)
    if index is None:
        return sec
    k = int(index) % len(sec)
    return sec[k:] + sec[:k]
```

```python
def cyclic_shift_to_centroid_seam(section, reference) -> np.ndarray:
    """Roll ``section`` by the one centroid-seam implementation.

    The roll lives in
    ``kenforma.sketch.profile_correspondence.cyclic_shift_to_centroid_seam``.
    This wrapper only returns that roll as an array. It does not
    reverse winding. ``None`` keeps the authored start. For a spline
    the seam is ``points[0]``, rebuilt on the same ``k/n`` knots.
    """
    sec = np.asarray(section, dtype=float)
    ref = np.asarray(reference)
    if len(sec) == 0 or len(ref) == 0:
        return sec.copy()
    from kenforma.sketch.profile_correspondence import (
        cyclic_shift_to_centroid_seam as roll_to_centroid_seam,
    )
    return np.asarray(roll_to_centroid_seam(sec, ref), dtype=float)
```
   - **Centroid.** T4 passes `reference` as the previous section after that section's own reverse and restart. The first section has no reference: it is not passed to `centroid_shift`. `centroid_shift` scores `(vertex − that section's centroid)` against `(reference[0] − mean(reference))`. Both vectors are projected onto the canonical Newell plane of `reference` (the Newell normal of `reference`, flipped so its largest-magnitude component is positive). Not the first section's plane, and not a raw unflipped Newell plane. The error is `atan2(||a × b||, a · b)`, unsigned, in `[0, π]`. Not `acos`. T4 calls `centroid_shift` and does not compute that angle. This is the code at `a507ef53`. Kernel checked the same comparison at `cf9ee621` (M1). It is unchanged.
   - **Restart band.** This is the return of `centroid_shift`, not a second implementation. Let the vertex pitch be `π / n` with `n = len(section)`. The helper returns a restart index when the authored start's error is **greater than** half a pitch (`errors[0] > π / n`) **and** the best vertex's error satisfies `best − π / (2n) < 1e-9`. That is the quarter-pitch gate plus the `1e-9` rad slack (`_ERROR_TIE_RAD = 1e-9` in `centroid_shift` at `a507ef53`, the same comparison Kernel checked at `cf9ee621`). An exact three-quarter pitch on a square is `π / 8`, and the float angle lands one ulp over, so the slack keeps that boundary inside the gate. Otherwise the helper returns `None` and the authored start is kept. A keep is not a wire change. `corr:auto1` is appended only when that return is a restart index, or when `section_winding` returns `did_reverse` True, or when unequal counts are reconciled. The start coordinates are not hashed.
   - **Start point.** The rule is `_vertex_start` and `_fold_cut` at `a507ef53`. Coordinates are not rounded: the return is the chosen vertex's authored coordinates, not a snapped or rounded point. Let `D` be the axis-aligned bounding-box diagonal of the vertex loop, `sqrt(dx² + dy² + dz²)` in the same unit as the coordinates (SI metres), and `tol = 1e-9 × D` (`_RELATIVE_TIE * _bbox_diagonal`). The score is `atan2(v̂·(P−C), û·(P−C))` in the canonical frame. `atan2` is in `(−π, π]`. A vertex on `−û` is at `+π`. `radius` is the largest `‖P−C‖`, one value for the whole loop, not the per-candidate radius. `ang_tol = tol / radius` when `radius > 0`. An angle within `ang_tol` of `−π` (`angle <= -π + ang_tol`) is folded by `+2π`, so `−π` is scored as `+π` and noise that steps just across the cut does not become the minimum. The tie uses that same largest radius: a folded angle is tied when `(angle − best) * radius <= tol`, including exactly `tol`. The tie breaks on the lowest vertex index in authored order. It does not break on `(x, y, z)`. A candidate whose arc length from the best angle is strictly greater than `tol` is not tied, and the smaller folded angle wins. On the unit normal, components whose absolute values lie within `1e-9` of the largest are tied and the lowest axis index wins (x, then y, then z), then that component is made positive. Without that band, `n ∝ (1, −1, 0)` flips `û` under `1e-12` mm noise. The two spellings of one direction are not a circular-distance tie between `−π` and `+π`. That wording is withdrawn: a vertex on the `−û` ray has one angle, and pairing the two spellings by circular distance from the best angle flips the hexagon start under `1e-15` mm noise. `a507ef53`'s fold does not. Kernel's probe of this code gave one start in 1000/1000 trials at `1e-15`, `1e-12`, and `1e-10` for the diamond, the hexagon, and the 45° square. The 45° ellipse started at `z = +1.5` every time. The clean starts are the diamond `(0, −10)` and the hexagon's 240° vertex. "Exactly `tol`" is the construction in T3's `test_candidates_exactly_tol_apart_tie_on_authored_index`: a centred symmetric loop with both candidates near angle 0. There, arc/`tol` measures `1 − 2.2e-16` and ties, and `nextafter` measures `1 + 2.2e-16` and does not. The same "exactly `tol`" placed at `−π/2` is not that test.

   `a507ef53` `profile_correspondence.py`:

```python
    radius = max((math.sqrt(_dot(delta, delta)) for delta in deltas), default=0.0)
    ang_tol = (tol / radius) if radius > 0.0 else 0.0
    folded = [
        _fold_cut(math.atan2(_dot(v_hat, delta), _dot(u_hat, delta)), ang_tol)
        for delta in deltas
    ]
    best = min(folded) if folded else 0.0
    if radius == 0.0:
        tied = list(range(len(points)))
    else:
        # Arc length ``(angle − best) · radius``. Exactly ``tol`` ties.
        tied = [
            i for i, angle in enumerate(folded)
            if (angle - best) * radius <= tol
        ]
    return _as_point(points[min(tied)])
```

```python
def _fold_cut(angle: float, ang_tol: float) -> float:
    """Keep the ``−û`` direction on the high side of the ``±π`` cut.

    ``atan2`` is in ``(−π, π]``. A vertex on ``−û`` is at ``+π``. Noise
    that pushes it just across the cut returns a value just above
    ``−π``, which would otherwise become the minimum and jump the start
    to that vertex. An angle within ``ang_tol`` of ``−π`` is that same
    direction, folded by ``+2π``. ``ang_tol`` is ``tol / radius``, so
    the band is the loop-scaled length tolerance, not a rounded
    coordinate.
    """
    if angle <= -math.pi + ang_tol:
        return angle + 2.0 * math.pi
    return angle
```

   T3's two tests, in `tests/test_profile_correspondence.py` at `a507ef53`. T4 does not copy them. `test_start_unchanged_at_1e_15_mm_noise`, `test_start_unchanged_at_1e_12_mm_noise`, and `test_start_tie_breaks_on_lowest_index_at_exact_tol` are not in that file.
   - `test_start_point_is_stable_under_coordinate_noise`. Noise at `1e-15` and `1e-12`, 200 trials, one fixed seed. The diamond's clean start is `(0, −10)`. The hexagon has a vertex on +X and its clean start is the 240° vertex. The 45° square stays on the frame whose dominant axis is the lowest tied index. The ellipse (major 3, rotation 30°, normal proportional to `(1, −1, 0)`) starts with `z > 0` (`z` about `+1.5`).
   - `test_candidates_exactly_tol_apart_tie_on_authored_index`. Two vertices whose folded angles differ by exactly `tol` tie, and the lower authored index wins, including when it is not the smaller angle. A gap one ulp past `tol` (`math.nextafter`) keeps the smaller angle.
   - **Start coordinates do not move a wire.** `deterministic_start_point` is called so a degenerate profile raises. The returned coordinates are not a roll, not a seam, and not a hash input. `hashing.py` does not append `corr:auto1` because of them. `step.py` calls the function before `AddWire` / `Add` and does not rebuild the edge at those coordinates. A polygon's first section keeps its authored vertex order: rolling it to the helper's start would rename `side_i` and move the solid's seam, which contradicts identity = nothing applied. Later sections move only when `section_winding` returns `did_reverse` True (the caller uses the `aligned` tuple the helper already reversed) or `centroid_shift` returns an `int`. A circle or an ellipse seam does not move. Existing circle and ellipse lofts keep today's solid, including `examples/eccentric_reducer.kenforma`.
   - **Identity.** No reverse, no restart, and no unequal count. Nothing is applied to the wire. `CheckCompatibility(False)`. No resample. Today's call. The off-centre squares stay at volume 496, not 416, and they are identity even though a raw 3D nearest vertex would have moved them. The 46° square twist stays at 878.2907, not 886.19, and keeps main's hash. The 60° square twist stays at 816.00 and keeps main's hash. A 45° rotation is exactly half a pitch, so it is kept (882.27).
   - **Cycled and non-similar.** An exact index cycle restarts: square-10 → square-8, volume 976, not 656. K5 (20×10 → 16×6, start cycled, authored error 132.88°, best 6.01°) restarts: volume within 1% of 1744 and not within 1% of 1184. Occ test `test_k5_nonsimilar_cycle_restarts`. The cycled inch duct restarts under `atan2` (the aligned vertex is exact). At and past (3/4)·pitch (67.5° on a square) a twist and a cycle are the same classification, and the band restarts.
   - **Tie inside the band.** This is a `centroid_shift` tie, not a start-point tie. Two vertices tie when their `atan2` errors differ by less than 1e-9 rad. If the authored start (index 0) is in the tie, `centroid_shift` returns `None`. If two or more other vertices tie for the best inside the quarter-pitch gate (the `1e-9` slack included) while the authored start is outside the half-pitch gate, the helper raises `CorrespondenceError` and the message is `ambiguous index`. That class is a `ValueError`. It is not a `FeatureBuildError`. The whole set of `CorrespondenceError` messages is listed under **Correspondence errors** below. A float step from 45° to 45.000001° must not flip a square's start: 45° is not greater than half a pitch. T3's fixture for that message is `_tie_section` in `tests/test_profile_correspondence.py`: four vertices at 80°, 5°, −5°, and 180°, and `test_a_tie_inside_the_gate_is_ambiguous_index` asserts `str(exc) == 'ambiguous index'`.
   - **Winding.** One function, `section_winding`, in `kenforma/sketch/profile_correspondence.py` at `a507ef53`, owned by T3. `profile_winding` is not a function in that file. Arguments are vertex sequences. For two vertex loops it uses the raw Newell vectors, not the canonical normals: the sign of `Newell(section) · Newell(reference)` after both normals are unit length. Canonicalising both would drop that sign. A negative dot reverses inside the helper with `[s0] + reversed(rest)` (the authored first vertex stays put) and the return is `(aligned, True)`. A non-negative dot returns `(authored, False)`. The caller does not reverse a second time. It passes `aligned` to `centroid_shift`. On reversed matched squares that order is reverse + restart 1 and volume 976 (the reversed solid before the helper is 144). `test_section_winding_owns_the_reverse` pins `did_reverse is True`, the `[s0] + reversed(rest)` tuple, and `centroid_shift(aligned, root) == 1`.

   Undefined winding does not return `None`. `section_winding` raises `CorrespondenceError('winding is not defined')` when `len(section) < 3` or `len(reference) < 3`, when either loop leaves its Newell plane by more than `1e-9` m (`_PLANE_LEAVE_M = 1e-9`, `1e-6` mm; both the section and the reference are checked), or when the absolute unit dot is `< 0.1` (`_WINDING_DOT_MIN = 0.1`). A zero-length Newell hits `_unit` and raises `CorrespondenceError('degenerate profile normal')` from inside `_leaves_plane` or the unit-dot step. That message is one of the four. Callers do not raise `FeatureBuildError` because the return was `None`. There is no `None` return.

   Circles and ellipses do not call `section_winding`. A `CircleProfile` is not a vertex sequence and is not iterable as a loop. Fewer than 3 points raises `winding is not defined`, which is the wrong path for a circle. The circle or ellipse edge is not reversed. A mixed circle/polygon pair, or a mixed ellipse/polygon pair, skips `section_winding` and takes the unequal-count `CheckCompatibility(True)` path. The polygon is not reversed for winding. Two circles, or a circle and an ellipse, also skip the call.

   `a507ef53` `section_winding`:

```python
def section_winding(
    section: Sequence[tuple[float, ...]],
    reference: Sequence[tuple[float, ...]],
) -> tuple[tuple[tuple[float, ...], ...], bool]:
    """Align ``section`` to the winding of ``reference``.

    ``hashing.py`` and ``step.py`` call this name. The sign is
    ``Newell(section) · Newell(reference)`` after both normals are
    unit length. A negative dot reverses the section with the one
    convention ``[s0] + reversed(rest)`` (the authored first vertex
    stays put). A non-negative dot returns the section unchanged.

    The result is not defined, and this raises
    :class:`CorrespondenceError` with message ``winding is not defined``,
    when the absolute unit dot is ``< 0.1`` or either loop leaves its
    Newell plane by more than ``1e-9`` m (``1e-6`` mm). Coordinates are
    SI metres. The vertex list's seam is not shifted; that roll is
    :func:`cyclic_shift_to_centroid_seam`.
    """
    sec = [_pad3(point) for point in section]
    ref = [_pad3(point) for point in reference]
    if len(sec) < 3 or len(ref) < 3:
        raise CorrespondenceError('winding is not defined')
    n_sec = _newell(sec)
    n_ref = _newell(ref)
    if (
        _leaves_plane(sec, n_sec)
        or _leaves_plane(ref, n_ref)
    ):
        raise CorrespondenceError('winding is not defined')
    dot = _dot(_unit(n_sec), _unit(n_ref))
    if abs(dot) < _WINDING_DOT_MIN:
        raise CorrespondenceError('winding is not defined')
    authored = tuple(_as_point(point) for point in section)
    if dot >= 0.0:
        return authored, False
    rest = authored[1:]
    aligned = (authored[0],) + tuple(reversed(rest))
    return aligned, True
```

   - **Correspondence errors.** `CorrespondenceError` is a `ValueError`. The helper raises it with exactly these four messages, and no others. The class docstring at `a507ef53` lists them. `{reason}` in the correspondence sentence is `str(exc)`, so it is one of these strings verbatim:
     - `ambiguous index`
     - `degenerate profile normal`
     - `a profile point has N coordinates; expected 2 or 3` — `N` is the point's length. The code formats `a profile point has {len(coords)} coordinates; expected 2 or 3`. One whole message is `a profile point has 4 coordinates; expected 2 or 3`.
     - `winding is not defined`
     OCC's follow-up PR maps every `CorrespondenceError`, including `winding is not defined`, to `FeatureBuildError` in `step.py` (OCC owns that file). The mapping is not limited to `ambiguous index`. `hashing.py` catches the same exception and does not raise `FeatureBuildError`. The hash behaviour after that catch is in row 7. Both callers follow that one rule. Neither raises on a `None` from winding, because `section_winding` does not return `None`.
   - **Unequal edge counts.** After winding, when both sections were vertex loops, `CheckCompatibility(True)`. A mixed circle/polygon pair skips winding and still takes this path. The triangle-quad fixture is BRepCheck valid, volume within 1% of 903.547075, and not within 1% of 739.473684. The circle-to-square fixture is valid and within 1% of 2967.416936, not of 1370.042497.
   - **Cannot resolve.** Maker not done, null shape, or a non-identity result that fails `BRepCheck_Analyzer`: the correspondence sentence. Do not export the invalid solid `CheckCompatibility(False)` returns for the triangle-quad. OCC's follow-up also checks, after the loft build, that each loft feature contributed at least one solid. If it did not, `step.py` raises `FeatureBuildError`. `evaluate` re-raises that class (`kenforma/export/step.py`, the `except FeatureBuildError: raise` around the feature walk). `export_step` then returns `success=False` with `Feature evaluation failed`. It does not report success while the registry still names that feature's faces on a solid that does not contain them.
   - **T1.** Plain test `test_t1_turbine_sections_are_identity`: the 32-point trailing-edge-start turbine sections at hub, mean, and tip are identity. The authored start is nearest, 9.748° and 8.575° off, so there is no restart and no `corr:auto1`. Occ twin in the same test module, marker `occ`: volume 70.2591 either way.
   - **Circles and ellipses.** Pass a `CircleProfile` or an `EllipseProfile` to `deterministic_start_point`. The return is the start coordinates in the canonical frame. `EllipseProfile.rotation` is the major-axis angle from `û`, counterclockwise about that canonical normal, in radians. A sketch normal of `(0, 0, −1)` uses the same frame and the same start as `(0, 0, +1)`, because the dominant component is made positive. The digest derives `rotation` in that frame. It does not negate `rotation` when the authored normal points the other way. T4 does not pick a point on the curve and does not call `circle_point` or `ellipse_point`. The seam does not move: `step.py` does not trim or rebuild the circle or ellipse edge at those coordinates. A circle or ellipse with no unequal-count reconcile is identity, including the eccentric reducer, so those coordinates do not append `corr:auto1`. Existing circle and ellipse lofts keep today's solid.
   - **Authoring.** Until OCC's B-spline exporter PR lands, authoring keeps refusing closed splines and mixed line+spline loops. That is T3 B1, and `a507ef53` does it. `_require_profile` raises `ValueError` for a closed `curve_points` profile and for a line loop mixed with a spline. The tests that would accept those profiles arrive with that exporter PR. This unit does not accept spline edges. T5 #2642 calls `Part.refuse_spline_on_wrap` after T3 merges. T5 is not a prerequisite of this spec. This unit does not call that function. A stray line beside an open spline is not that mixed loop. T3 names it `stray_spline_line_message` in `kenforma/sketch/_catmull.py` at `a507ef53`. The message says the sketch holds open `curve_points` beside a line that does not close one loop with it within `1e-7` m, and that an open spline plus a stray line is not a profile. `JOIN_TOL_M = 1e-7` in `kenforma/sketch/_spline_loop.py` is that same tolerance. This unit does not implement a second stray-line check. It names T3's refusal and leaves the call on T3.

```python
def stray_spline_line_message(method: str, arg: str, sketch: str,
                              curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', which holds open "
        f"curve_points '{curve}' beside a line that does not close one "
        f"loop with it within 1e-7 m. An open spline plus a stray line "
        f"is not a profile."
    )
```

   - **T3 owns the helper, including the spline seam.** A periodic spline has one edge and one vertex. T3's 90° seam test lives with the helper. This unit does not implement seam alignment or guide-to-curve distance. Node-polygon winding, when a spline section is a vertex loop, is `section_winding`, not a second copy in the loft build. Probe, for T3, not a T4 test: seam 0° volume 2092.3786; seam 90° 1434.2054 (`CheckCompatibility(True)` 2077.4731); seam 180° 801.3455 (`True` 2059.0014); reversed 680.8763 (`True` 2092.3786). A guide through a non-seam point builds 2092.512.
   - **T7.** The 28-blade benchmark stays unguided and identity. Its pins (volume 14321.525046, 817 faces) hold. This unit does not re-pin them. A polyline guide on that fuse is 1823 faces against 927 for `ThruSections`; that is why the benchmark stays unguided.

7. **Identity lofts keep their hash. A change that is applied does not.** `GEOMETRY_HASH_VERSION` stays **1**. No new parameter key on an identity loft. Append one line, the token `corr:auto1`, to that loft feature's own digest (`_feature_digest`), after the parameter lines, only when auto correspondence **applies** a reverse, a restart, or an unequal-count reconcile. A keep, including a 46° or 60° square twist whose authored start is not the nearest vertex, does not append the token. Identity lofts stay byte-identical to main, the same way a part with the rollback bar up omits `rollback|<index>`.

   The digest does not see section vertices today: `params['sketches']` is a list of names and is not a `_REFERENCE_KEYS` entry. Do not add `sketches` to `_REFERENCE_KEYS` (that would change every loft hash). Passing the part into `_feature_digest` is a phase-2 change. On this tree `_walk_feature_digests` (`kenforma/geometry/hashing.py:418`) calls `_feature_digest(node, resolved)` and does not pass the part. Phase 2 adds that argument on the walk `part_geometry_hash` uses. For `kind == 'loft'` the digest looks up those sketch names on the part, reads world coordinates in SI metres via the sketch plane (the inch duct in `tests/test_loft_builds.py` is already metres at the DSL boundary; see row 6), builds a `VertexLoop` or vertex sequence, a `CircleProfile`, or an `EllipseProfile`, and calls `deterministic_start_point`, `section_winding`, and `centroid_shift`. A circle or an ellipse is not passed to `section_winding`. A mixed circle/polygon pair skips that call and uses the unequal-count path. The sketch object is not the argument. `EllipseProfile.rotation` is the angle in the canonical frame from row 6, so a normal of `(0, 0, −1)` and `(0, 0, +1)` share one start. The token is the only added payload, and it is decided here, not inside the helper: append `corr:auto1` when `centroid_shift` returns an `int`, or `section_winding` returns `did_reverse` True, or unequal counts are reconciled. A keep (`None` from `centroid_shift`, `did_reverse` False, no unequal reconcile) omits it. The coordinates from `deterministic_start_point` are not hashed and are not, by themselves, a restart. That is the same rule as before: restart, reversal, or unequal counts only.

   `feature_geometry_hash(node, part)` with `resolved` omitted uses that same walk, so the name-keyed view includes `corr:auto1` when the own digest does. `feature_geometry_hash(node)` with `part=None`, and a call that passes `resolved=`, go straight to `_feature_digest` without the part (`:460-463`). Those two paths do not look up sketches, do not call the helper, and do not append `corr:auto1`. They are not the line `part_geometry_hash` writes. A caller that wants the correspondence token passes the part and does not pass `resolved`.

   **Hash after catching `CorrespondenceError`.** One rule, for every message, including `winding is not defined` and `ambiguous index`. `hashing.py` at `a507ef53` does not import `FeatureBuildError` and does not catch `CorrespondenceError`, because phase 2 has not landed. Its imports and its digest are:

```python
from __future__ import annotations

import hashlib

from kenforma.geometry.face import FaceStatus
```

```python
def _feature_digest(node, resolved: dict) -> str:
    """Hex digest of one feature's own kind, name, parameters, suppression.

    ``resolved`` maps a name to the combined digest of every earlier
    feature that carries it. The name is in the digest because face
    identifiers derive from it. The feature's position is not: the part
    hash records that by writing one line per feature, in build order.
    ``created_at`` is not in it either.
    """
    name = getattr(node, 'name', '')
    kind = getattr(node, 'kind', '')
    params = getattr(node, 'params', None) or {}

    lines = [f'kind|{kind}', f'name|{name}']
    for key in sorted(params, key=str):
        where = f'feature {name!r} ({kind}) parameter {key!r}'
        if key in _REFERENCE_KEYS:
            text = _reference(params[key], resolved, where=where)
        else:
            text = _value(params[key], where=where)
        lines.append(f'param|{key}|{text}')
    if getattr(node, 'suppressed', False):
        lines.append('suppressed|true')

    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()
```

   `rg` of `a507ef53:kenforma/geometry/hashing.py` finds those two imports and no `except`, no `FeatureBuildError`, and no `CorrespondenceError`. `_walk_feature_digests` calls `_feature_digest(node, resolved)` once per node in `part._features` and returns that node with its digest. Today a loft's digest is kind, name, parameters, and suppression. It does not call the helper, so undefined winding does not reach this file yet.

   Phase 2 keeps that shape and adds one catch. `hashing.py` still does not import `FeatureBuildError` and still does not raise it. It catches `CorrespondenceError`. On that catch it does not append `corr:auto1`, does not choose an index, and does not drop the feature. `part_geometry_hash` does not raise. It writes one `feature|{name}|{digest}` line for every node in `_features`. It does not look at export success. A loft that authoring registered, and that `step.py` later refuses, still contributes that line: the digest is the feature's kind, name, and parameters, with no `corr:auto1`. `{reason}` on the export path is `str(exc)` for the same exception. A refused feature contributes nothing only when it was never registered. The two-guide `ValueError` is that case: it is raised before `_register_feature`, so there is no loft line. A `CorrespondenceError` is not that case. The tie is not recorded as an applied correspondence. Export does not succeed: OCC's follow-up turns the same exception into `FeatureBuildError`, and `export_step` returns `success=False`.

   Plain test `test_part_geometry_hash_keeps_the_line_after_correspondence_error` pins that catch. It does not use OCC. Two registered lofts:
   - The outlet section is T3's 80° / 5° / −5° / 180° tie (`_tie_section`, `test_a_tie_inside_the_gate_is_ambiguous_index`). `centroid_shift` raises `CorrespondenceError('ambiguous index')`.
   - One section is T3's off-plane quad from `test_section_winding_owns_the_reverse`, in SI metres: `(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 1e-6)`. That vertex is `1e-6` m off the plane, which is greater than `1e-9` m, so `section_winding` raises `CorrespondenceError('winding is not defined')`.
   For each loft, `part_geometry_hash` does not raise, the loft's `feature|{name}|` line is present, and `corr:auto1` is absent from that digest.

   A second, separate hash move: `_loft_n_sides` returns `None` when `guides` is set, so a guided equal-square loft renames `side_0..3` to `.lateral`. Keeping `side_i` is rejected because the polyline pipe changes the face count (the 3-section blade goes from 6 faces to 10). This move is not `corr:auto1`.

   **Hash derivation (named fixtures).** Two different guided-square parts have been used on this track. Do not mix their pins.

   1. Kernel p5 probe **`sqg`**: squares ±5 → ±3 mm, XZ rail (5, 0) → (3, 10), feature name `Loft`. On main `52521a08` the lateral rename alone moved `sha256:eacc0ca2b25707c10baafef945c34427b328455d15b226ccda854aa1b5c7669c` → `sha256:fd19116b3ff0f1ecefc0eb824c791f71d3bc731cbf084ae72035dcc107bbb4e8`. That pair is **not** this unit's pin. `fd19116b` is not an older hash form of `eq`/`Box`.
   2. T4 pin fixture **`eq` / feature `Box`**: 10 mm squares from (0, 0) to (10, 10), XZ rail (0, 0) → (0, 10). Main's `part_geometry_hash` on origin/main `5db6e3b3` (side_i names, `guides` not a reference) is `sha256:b96e20a1eb0b7a5b59d5050fd2899a6b26a02d9117e1fddf6a650616606bf278`, computed by running that tree, not by monkeypatching this head. This head's pin is `sha256:2a1fe3e407239452cd725140182c17b4de7f9fb69fb26be15db53b7b6b64a96f` (`.lateral` + `guides` in `_REFERENCE_KEYS`). `test_guided_equal_square_lateral_hash` pins the head value and the `.lateral` names. `test_changing_a_guide_changes_the_part_hash` moves the rail 1 µm and asserts both the part hash and the loft digest change.

   A monkeypatch of `_loft_n_sides` on this head restores `side_i` names but is still this head's hasher (guides stay a reference). That digest is not main's.

   Plain tests for the token:
   - `test_duct_identity_hash`: `tests/test_loft_builds.py` `duct(lofted=True)` keeps `sha256:410a3a97a838c4e29e0c1d62e366867ed267148c82989c51a04df0444897befe`.
   - `test_cycled_duct_hash_restarts`: the same duct with the outlet polyline cycled one vertex differs from main's `sha256:74e30029b20c8584c88f9d173bd56732f7a6b9ef9e2d1971705df3b67cd70130` and starts with `sha256:fd88b08f` (the `atan2` restart; `acos` would have left `74e30029`).
   - `test_twist_keeps_main_hash`: the 46° and 60° square twists equal the hash main assigns to that same part.
   - `test_eccentric_squares_stay_identity`: the off-centre squares keep main's hash.
   The eccentric reducer is an identity loft and keeps its solid and its hash.

8. **Bad arguments are refused in the kernel, before OCC.** Plain tests: `continuity='C3'`, `max_degree=0`, `parametrisation='arc'`, a non-bool `smooth`, and `parametrisation` set together with `smooth=True` raise `ValueError` naming the argument. The last one is `test_smooth_with_parametrisation_refused`, because `SetSmoothing` ignores `ParType`. Empty guide, circle guide, and curve-only guide stay refused. `test_two_guides_refused` lives here too. Authoring keeps refusing closed splines and mixed line+spline loops until OCC's B-spline exporter PR lands. The stray-line refusal stays T3's `stray_spline_line_message`. This unit does not accept spline edges. It stacks on T3 for `deterministic_start_point`, `centroid_shift`, and `section_winding` and does not implement that helper.

9. **A user can reach the new options.** The command palette lists `Loft…` (`PALETTE_COMMANDS` key `loft`, group Features). The loft dialog can set smooth, continuity, max degree, and parametrisation, and confirming a non-default value rewrites those keywords into `part.loft`. Defaults, including `chord`, are omitted. When the sections are polygons and a guide is set, the dialog says the profile is swept along the guide. UI tests: the palette row is findable by `loft` and `continuity`; a smooth confirm contains `smooth=True`; a default confirm does not; `test_polygon_guide_dialog_says_swept`.

10. **A guided or optioned loft does not vanish silently.** The compiler keeps refusing the unguided frustum when `guides` is set. This PR does not draw the pipe. GPU follow-up is TJ-T2, branch `cursor/tj-t2-loft-viewport`. A successful run warns in the same panel as the unbuilt-feature notice (`kenforma/ui/mainwindow.py:11260`). The sentence names the loft and says the viewport is not drawing that guided or smoothed surface (TJ-T2). It is raised when `guides` is set, or when smooth / continuity / max degree / a non-default parametrisation is set on a loft the compiler does not emit. A historical 2-section XY circle or rectangle loft with no new options still draws and does not warn.

### Refusal sentences

Each sentence is the whole message. Tests compare equal, not a substring, except row 2's wrap refusal which stays a contains-check as written there.

| Case | Sentence | Test |
|---|---|---|
| Two or more guides | `Part.loft(...) follows one guide curve. '{name}' was given {n} guides.` | `test_two_guides_refused` (plain) |
| Pre-check | `'{name}': guide '{guide}' does not touch section '{section}' (distance {d} mm, limit 1e-4 mm).` | `test_guide_does_not_touch_precheck` (occ) |
| Post-check, distance | `'{name}': loft guide is off the solid (max distance {d} mm, limit 0.05 mm).` | `test_loft_guide_postcheck` (occ) |
| Post-check, volume | `'{name}': loft guide produced non-positive volume ({v} mm^3).` | `test_loft_guide_postcheck` (occ) |
| Maker not done | `'{name}': loft was not done (pythonocc {version}, smoothing={smooth}, continuity={continuity}, max_degree={degree}).` | `test_c2_degree_4_not_done` (occ) |
| Correspondence | `'{name}': loft correspondence could not be resolved ({reason}) for sections {names}.` | `test_loft_correspondence_refused` (occ) |
| Loft contributed no solid | `'{name}': loft contributed no solid.` | `test_loft_contributed_no_solid_is_refused` (occ) |
| Loft BRepCheck invalid | `'{name}': loft is not a valid solid.` | `test_unguided_loft_refuses_invalid_brep` (occ); `test_krb_2887_periodic_wire_is_refused_as_invalid` (occ) |
| Loft not closed | `'{name}': loft is not closed.` | `test_guided_postcheck_refuses_open` (occ) |
| Loft reversed | `'{name}': loft is reversed.` | `test_reversed_loft_solid_is_refused` (occ) |
| Unequal-count spline | `'{name}': spline lofts with unequal node counts need T4 vertex correspondence.` | `test_unequal_count_spline_loft_is_refused` (occ); source pin in `test_mixed_spline_polygon_t4_refusal_is_gone_on_both_paths` |
| 3-tuple `_points_si` | `_points_si must be 2-D sketch coordinates, not a 3-tuple.` | `test_points_si_3_tuple_is_refused_by_the_hash` (plain); `test_points_si_later_3_tuple_is_refused_on_evaluate` (occ) |

`{version}` is `OCC.VERSION`. `{d}` and `{v}` are the measured values in the same fixed formatting the test builds (shortest round-trip that still distinguishes the failing measurement from the limit). `{reason}` is `str(exc)` when the failure is a `CorrespondenceError`, and otherwise one of `maker not done`, `null shape`, or `invalid solid`. The four `CorrespondenceError` messages, verbatim, are `ambiguous index`, `degenerate profile normal`, `a profile point has N coordinates; expected 2 or 3` (for example `a profile point has 4 coordinates; expected 2 or 3`), and `winding is not defined`. `{names}` is the section names in loft order, comma-separated. `{n}` is the guide count. The correspondence test uses a section that leaves its plane by more than `1e-9` m (`1e-6` mm). `section_winding` raises `CorrespondenceError` and `str(exc)` is `winding is not defined`. OCC's follow-up maps every `CorrespondenceError` to this sentence in `step.py`. `hashing.py` catches the same exception, does not import `FeatureBuildError`, and keeps the feature line, with no `corr:auto1` (row 7). Plain test `test_part_geometry_hash_keeps_the_line_after_correspondence_error` pins that catch for `ambiguous index` and for `winding is not defined`.

**Loft result gate (fold 9).** `_require_loft_result_valid` runs exactly once per loft, at `_apply_feature`. `_loft_positive_orientation` runs immediately before it and flips a solid whose signed GProp mass is already negative (ThruSections of the 0/45/90 Bend emits that without anyone calling `Reversed()`). Order: null / not-a-solid → `'{name}': loft contributed no solid.`; one `BRepCheck_Analyzer` (an exception counts as invalid) → `'{name}': loft is not a valid solid.`; `BRep_Tool.IsClosed` on every shell, with no `shape.Closed()` or `shell.Closed()` short-circuit → `'{name}': loft is not closed.`; signed GProp volume `> 0` (the orientation check: `shape.Reversed()` of a positive-volume solid flips the sign; a sewn/ThruSections solid often already carries `TopAbs_REVERSED` while the volume is still positive, so that flag is not consulted) → `'{name}': loft is reversed.`. A `MakePipeShell` / `ThruSections` maker failure or exception keeps the maker-not-done sentence. BRepCheck does not detect self-intersecting laterals (`_catmull.THIN_TRAILING_EDGE_M`).

### Test edits fold 0 missed (`tests/test_loft_guides_sweep_spine.py`)

The file is 25/25 on both wraps at `52521a08`. Phase 2 updates these three, and does not leave them as source pins of the old probe:

- `test_guided_loft_export_writes_or_refuses` (`:665-678`) stops branching on `_thru_sections_guide_callable`. The arc-rail reducer writes a non-empty STEP file. The kinked rail does not, and the message is the post-check distance sentence.
- `test_the_evaluator_adds_guides_and_a_spine` (`:270-281`) stops requiring `_thru_sections_attach_guides`, `_thru_sections_guide_callable`, and `_THRU_SECTIONS_GUIDE_ATTRS`. It requires `BRepOffsetAPI_MakePipeShell`, `BRepFill_ContactOnBorder`, `_make_pipe_shell`, `SetMode(False)`, both loft calls passing `with_correction=False`, `with_correction` present on `_make_pipe_shell` with no default, and the continued absence of a direct `maker.AddGuide(` call.
- The module docstring (`:8-11`) stops saying pythonocc has no guide-curve method and that every `guides=` loft is refused at evaluate. It states the circle path, the polygon sweep, and the named refusal when neither `MakePipeShell` nor `AddGuide` exists.

`test_a_guided_ring_section_is_still_refused` (`:618-652`) still sees `circles`. The UI `guides=` tests and the GLSL honesty test stay as they are.

## Lead rulings

The record is PR #2644 issuecomment-5849248719, cross-linked on #2643. Every ruling in this section cites that comment. These eight items are Lead-final. Merge is Lead's.

Fold 6 cited issuecomment-5849040859. That comment is Kernel's REQUEST CHANGES. It is not this record.

| # | Ruling | Source |
|---|---|---|
| 1 | Authoring refusal stays. T3 restores main's refusal of closed splines and mixed line+spline loops until OCC's B-spline exporter lands in its own PR. The merges are not coupled, because accepting them now gives silent wrong solids (Kernel B1). | PR #2644 issuecomment-5849248719, item 1 |
| 2 | `CorrespondenceError` is mapped to `FeatureBuildError` in `step.py` by OCC's follow-up PR, since OCC owns `step.py`. The spec lists all three messages and states the hash behaviour after the catch. | PR #2644 issuecomment-5849248719, item 2 |
| 3 | The single winding owner is a third function in `profile_correspondence.py`. `cyclic_shift_to_centroid_seam` is removed from `_catmull.py`, or made to call that function. | PR #2644 issuecomment-5849248719, item 3 |
| 4 | Circle and ellipse seams do not move in T3/T4. Existing circle-loft solids are pinned by a test. | PR #2644 issuecomment-5849248719, item 4 |
| 5 | T3's "step.py not yet wired" test carries a merge note. OCC's follow-up flips it in the same PR. | PR #2644 issuecomment-5849248719, item 5 |
| 6 | T5 calls `refuse_spline_on_wrap` after T3 merges, with a merge note on T5. No stacking. | PR #2644 issuecomment-5849248719, item 6 |
| 7 | Start-point candidates are compared with a tolerance scaled to the loop size (about `1e-9 ×` the bbox diagonal). Values within tolerance count as tied, and ties break on the lowest vertex index in authored order. Rounding to a fixed grid is not allowed. Tests cover noise at `1e-15` and `1e-12`, plus a case exactly at the tolerance. | PR #2644 issuecomment-5849248719, item 7 |
| 8 | OCC's follow-up checks, after the loft build, that each loft feature contributed at least one solid. If it did not, `step.py` raises `FeatureBuildError`. `step.py` does not report success with a missing loft. | PR #2644 issuecomment-5849248719, item 8 |

## Implementation plan

Phase 2 is one branch, hunks split by owner. A seat does not edit another seat's files.

### Kernel

- Do not add `kenforma/geometry/loft_correspondence.py`. Import `deterministic_start_point`, `centroid_shift`, and `section_winding` from `kenforma/sketch/profile_correspondence.py`. That file is T3's, at `2c06badb` (code identical to `a507ef53`). T4 does not edit it and does not copy the start-point, centroid-shift, or winding arithmetic into `part/`, `geometry/`, or `export/`.
- `kenforma/part/__init__.py`: `smooth`, `continuity`, `max_degree`, `parametrisation`. Store a key only when it is not the historical default. Omit `chord`. Refuse `parametrisation` with `smooth=True`. Validate row 8. Refuse two or more guides with the quoted sentence before `_register_feature`. Leave the closed-spline and mixed line+spline refusals in place until OCC's B-spline exporter PR lands.
- `kenforma/geometry/hashing.py`: phase 2 makes `_walk_feature_digests` pass the part into `_feature_digest`. That is the walk `part_geometry_hash` writes. For `kind == 'loft'` only, build a `VertexLoop` or vertex sequence, a `CircleProfile`, or an `EllipseProfile` from the named sketches in world coordinates (SI metres) via the sketch plane, and call `deterministic_start_point`, `section_winding` (vertex loops only), and `centroid_shift`. Do not pass the sketch. Do not pass a circle or an ellipse to `section_winding`. `EllipseProfile.rotation` is the canonical-frame angle from row 6. Do not import `FeatureBuildError`. Catch `CorrespondenceError`, including `winding is not defined`, and do not append `corr:auto1`. Do not omit the feature line: a registered loft still contributes its parameter digest (row 7). `part_geometry_hash` does not raise. `feature_geometry_hash` with `part=None`, or with `resolved=` passed, does not classify and does not append the token. Append `corr:auto1` when `centroid_shift` returns an `int`, or `section_winding` returns `did_reverse` True, or unequal counts are reconciled. Do not add `sketches` to `_REFERENCE_KEYS`. Do not bump `GEOMETRY_HASH_VERSION`. The module comment that a unique-name hash change must bump the version does not apply to a line that identity lofts omit; say that next to the `rollback|` note. The lateral rename is the propagation change, not a second token. Do not import `circle_point` or `ellipse_point`. Pin the catch with `test_part_geometry_hash_keeps_the_line_after_correspondence_error`.
- `kenforma/geometry/_propagation.py`: `_loft_n_sides` returns `None` when `guides` is set or the section vertex counts differ. Equal polygons with no guides keep `side_i`.
- Do not edit `kenforma/ai/_tools.py`.

### OCC (`kenforma/export/step.py`)

- No guides and no new options: today's `ThruSections` call, unchanged.
- One circle guide, one polygon guide, the pre-check, the post-check (21 guide samples, 4 points per circle section including ±90° from the tilt axis, under 3 s on the arc-rail reducer), and wrapped `Build` / `MakeSolid`, as in row 1. Two or more guides are already refused in the kernel.
- Smoothing setters only when requested on an unguided loft. Not-done is the maker-not-done sentence.
- Call `deterministic_start_point`, `section_winding`, and `centroid_shift` before `AddWire` / `Add`. Use world coordinates in SI metres via the sketch plane. Do not move a circle or ellipse seam to the start coordinates, and do not roll the first polygon onto them. Existing circle and ellipse lofts keep today's solid. Do not call `section_winding` for a circle, an ellipse, or a mixed circle/polygon pair (that pair is the unequal-count path). When both sections are vertex loops, use the `aligned` tuple `section_winding` returns and then apply `centroid_shift` to that tuple. Do not reverse a second time. Map every `CorrespondenceError` (all four messages, including `winding is not defined`; `{reason}` is `str(exc)`) to `FeatureBuildError`. Do not reimplement the start point, the angle test, or the Newell dot in this file. Do not import `circle_point` or `ellipse_point`.
- After the loft build, check that each loft feature contributed at least one solid. If it did not, raise `FeatureBuildError`. `evaluate` already re-raises that class, so `export_step` returns `success=False` and does not report success with that feature's faces named on a solid that lacks them.
- **`_make_pipe_shell` in this file is the shared `BRepOffsetAPI_MakePipeShell` helper. Added by T4; T6 extends.** One definition. T4 calls it on both loft guide paths and does not construct `MakePipeShell` anywhere else. The function takes the spine, the frame, the contact mode, `CurvilinearEquivalence`, `with_contact`, and `with_correction`. `with_correction` is required and has no default. T4 passes `False` on both loft paths. `MakeSolid()` is checked; a `False` return is a failure. The guided path then runs `BRepCheck_Analyzer` and a closure check and raises `FeatureBuildError`. Flags:

  | Caller | Spine | Frame | `with_contact` | `with_correction` |
  |---|---|---|---|---|
  | Loft, all circles, one guide | Polyline through section centres | `SetMode(guide, True, BRepFill_ContactOnBorder)` | `False` | `False` |
  | Loft, polygons, one guide | The guide | `SetMode(False)` CorrectedFrenet | `False` | `False` |
  | T6 circle sweep, no twist (unchanged) | The spine sketch | `SetMode(True)` Frenet | `True` | `True` |
  | T6 general sweep, polyline or B-spline | The path | `SetMode(False)` CorrectedFrenet | `False` | `False` |
  | T6 general sweep, helix | The path | `SetMode(gp_Dir(axis))` binormal along the axis | `False` | `False` |
  | T6 twist | The path, plus auxiliary spine on that base frame | `CurvilinearEquivalence=False`, `BRepFill_NoContact` | `False` | `False` |

  T4 does not change T6's Frenet circle sweep or its twist contact. `CurvilinearEquivalence=False` is not used on a loft guide. Corrected Frenet is not described as T6's default frame. T6's circle sweep still passes `with_correction=True` explicitly, because the parameter has no default.

### UI

- Palette row and dialog fields for row 9. Rewrite only non-default keywords. Polygon-guide copy says the profile is swept along the guide.
- Drawing-context bucket for palette key `loft` if the tagger requires one.
- Notice for row 10. Do not edit `kenforma/ui/gl/`.

### Tests

- Kernel plain: parameter keys, the hashes in row 7, the lateral hash, `ValueError`, `test_two_guides_refused`, `test_t1_turbine_sections_are_identity`, `test_twist_keeps_main_hash`, `test_eccentric_squares_stay_identity`, and `test_part_geometry_hash_keeps_the_line_after_correspondence_error` (the 80°/5°/−5°/180° `ambiguous index` loft, and the off-plane `winding is not defined` loft: `part_geometry_hash` does not raise, the `feature|{name}|` line is present, `corr:auto1` is absent). T3's start-point tests are `test_start_point_is_stable_under_coordinate_noise` and `test_candidates_exactly_tol_apart_tie_on_authored_index` in `tests/test_profile_correspondence.py`. T4 does not copy them.
- OCC: rows 1 through 6, including K5, the arc-guide trihedron lock, `test_polyline_guide_blade` as the regression against `with_correction=True`, `test_tilted_reducer_bottom_postcheck`, both sides of each tolerance, the three edits above, and the quoted sentences. Marker `occ`. Smoothing tests do not branch on a version-specific failure.
- UI: palette, dialog rewrite, sweep wording, notice text.

### Out of scope

- Spline edges, and any start-point, centroid-shift, or winding implementation. T3 owns that helper, including `section_winding`. T4 imports it. Closed splines and mixed line+spline loops stay refused at authoring until OCC's B-spline exporter PR lands. The stray line beside an open spline stays T3's `stray_spline_line_message`. The 90° seam test stays T3's. `cyclic_shift_to_centroid_seam` stays T3's roll in `profile_correspondence.py`. `_catmull.py` thin-calls that roll and does not wind.
- Drawing the guided surface (TJ-T2).
- Changing T6's circle-sweep or twist contact, beyond calling `_make_pipe_shell`.
- Re-pinning the T7 28-blade benchmark. It stays unguided.
- `cut_loft`, `SetCriteriumWeight`, `GeomFill_Gordon`, `BRepOffsetAPI_MakeFilling`.
- `docs/STATUS.md` and `ROADMAP.md`.

## Dependencies

- Stacks on TJ-T3 (`cursor/tj-t3-spline-profiles`, #2643) at `2c06badb` (code identical to `a507ef53`) for `kenforma/sketch/profile_correspondence.py`. Phase 2 calls `deterministic_start_point`, `centroid_shift`, and `section_winding` from that module. It does not land a second copy. T3 owns the 90° seam test. `a507ef53` matches the reference plane, the `1e-9` rad quarter-pitch slack, the start-point `tol`, the `−π` fold, the largest-radius arc, and `section_winding`. Authoring on that branch keeps refusing closed splines and mixed line+spline loops until OCC's B-spline exporter PR lands, and it names the stray line with `stray_spline_line_message`.
- Names TJ-T2 (`cursor/tj-t2-loft-viewport`) as the GPU follow-up. The row 10 notice is the in-PR viewport contract.
- T6 (#2646, `cursor/tj-t6-general-sweep`) owns `_make_pipe_shell`. T4 calls it. A guide remains a planar open sketch on a principal or offset plane. T5 (#2642) is not a prerequisite. After T3 merges, T5 calls `refuse_spline_on_wrap`. This unit does not.
- OCC's follow-up owns the `step.py` hunks: the `CorrespondenceError` → `FeatureBuildError` mapping, and the post-build check that each loft feature contributed at least one solid.
- T7's benchmark stays the unguided identity loft so the existing pins hold.
