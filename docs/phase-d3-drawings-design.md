# Phase D3 — Multi-view drawings, advanced dimensions, PDF output

**Author:** Andrew Duggleby
**Status:** Phase D3 ✅ Done. Thread A ✅, Thread B ✅ (B1–B5 shipped), Thread C ✅ (C1 + C2 shipped).
**Estimate:** ~3 weeks across 9-10 reviewable commits (this design doc + 3 threads of work).
**Predecessor:** Phase D2, shipped May 2026 at HEAD `ab3d312`. D2 delivered the SVG-only single-view single-dimension-type pipeline. This phase makes the output actually look like an engineering drawing.

**Where we are (2026-05-18):**
- Thread A closed at HEAD `b4e143c`. Local OCC suite: 1466+ passing
  before A2; sandbox: 1325 passing after A2's +29 tests.
- A1 surfaced and fixed a major SDF→BREP bug (`_extrude` ignored
  `params['direction']`) plus a face-orientation-honoring bug in
  the matcher and the polyline binner. Carry-forwards documented
  per-thread.
- Thread C ✅ Done. C1 (PDFBackend skeleton) and C2 (full PDF view +
  annotation + title-block rendering with reportlab) shipped. Phase
  D3 is complete; the drawing pipeline now produces both SVG and
  PDF output with full Y14.5 dimension type coverage.

---

## Goal

A `.kendraw` file that loads a part, declares a *layout intent* ("three-view", "iso + front"), and emits a printable PDF with multiple orthographic views, section/detail callouts where requested, and the full Y14.5 dimension vocabulary (linear, radial, diametral, angular, ordinate, baseline).

By the end of D3, Andrew can preview a drawing of any shipped part — bracket, coffee_mug, pipe_reducer, b165_flange, gearbox_flange — that someone could plausibly mistake for a real engineering drawing at a glance. (It won't have GD&T or release-grade Y14.5 polish yet — that's D5.)

## Three threads

The work splits into three independent threads, sequenced for clean review:

| Thread | Concern | Estimate | Why first / next / last |
|---|---|---|---|
| **A** | Geometric provenance: face-binding fix + minimal NamedEdge | ~1 week | Foundation everything else builds on. Lands first so the rest of D3 doesn't keep working around the binding-drift bug. |
| **B** | Drawing primitives: section/detail views + 5 new dimension types + auto-layout | ~2 weeks | The visible feature work. The bulk of the user-facing change. |
| **C** | PDF backend via reportlab | ~3-4 days | Independent of A and B; could land in parallel but slots cleanly as the closer. |

Each thread is N commits. Each commit leaves the suite green.

---

## Decisions locked

These five mirror the questions from the kickoff conversation, plus three additional ones the design forced:

### D-1. Section views: named-plane reference

```python
section = d.view(SectionView(
    part         = part,
    cutting_plane = part.named_face('Boss1.lateral'),     # NamedFace
    offset       = 10.0 * mm,                              # along plane normal, optional
    projection   = 'front',                                # which way the camera looks at the cut
    pos          = (216, 100),
))
```

The cutting plane is a `NamedFace` (existing D1 vocabulary). The `offset` shifts the cut along the face's normal — a positive offset moves the cut "above" the face per its outward-pointing normal. `projection` controls the camera orientation looking AT the cut.

The internal implementation runs HLR on the part *intersected with a half-space*. OCC's `BRepAlgoAPI_Section` plus `BRepAlgoAPI_Common` (for the kept portion) gives us this; we project the result the same way `OrthographicView` does.

### D-2. Auto-layout, user-overridable

```python
d.standard_layout('three_view')              # top + front + right
d.standard_layout('iso_with_front')           # iso + front
d.standard_layout('front_only')               # the D2 default
```

Each named layout returns the views it created. The user can adjust:

```python
top, front, right = d.standard_layout('three_view')
front.move_to(200, 150)                       # post-hoc override
```

`standard_layout` computes view positions from the part's overall bbox + the sheet's usable area (sheet minus title-block reservation) with conventional margins (≥10 mm between views). For three-view, the positions are constrained by Y14.3 third-angle: top sits above front, right sits to the right of front, all aligned.

Custom user layouts via `d.view(...)` still work — `standard_layout` is a convenience, not a replacement.

### D-3. PDF via reportlab

`get_backend('pdf')` returns `PDFBackend`, which mirrors the structure of `SVGBackend` (same `render_sheet` / `render_view` / `render_annotation` / `render_title_block` hooks; same Y-up math via reportlab's `Canvas.translate` + `scale(1, -1)`).

Reportlab is an explicit choice over SVG-to-PDF conversion. Real PDF authoring gives us text-rendering control (we control which fonts the output uses; SVG-to-PDF inherits whatever rendered the SVG), and the LaTeX/TikZ backend in D5 will use a similar canvas-walking pattern.

### D-4. NamedEdge — minimal

`NamedEdge` exists only as derived data from `NamedFace`. There is no `propagate_edges` step. The geometry layer adds:

```python
face = part.named_face('Boss1.top')
edges = face.edges                # list[NamedEdge]
e = edges[0]
e.start, e.end, e.midpoint        # 3D points
e.identifier                       # 'Boss1.top.edge_0'
```

`face.edges` is computed lazily from the OCC face's wire enumeration. Stable ordering within a single Part instance (so `edges[0]` always means the same edge), but indices aren't semantically meaningful — `edges[0]` might be the "north" edge on bracket and the "south" edge on something else.

This is enough to anchor dimensions: `LinearDimension(from_=top.endpoint(e.start), to_=top.endpoint(e.end))` measures along an edge. Naming individual edges meaningfully (`face.north_edge`, `face.start_edge` for revolves) is a D5+ refinement when GD&T datum specifications need named edges.

### D-5. Thread sequence: A before B before C

Locked from the kickoff. Thread A's face-binding fix unblocks Thread B's section views (which need provenance-correct named faces to specify the cut plane), and Thread C is independent so it goes last.

### D-6. Face-binding fix: smart binding in drawings/ (Option Y from kickoff)

The fix lives in `kenforma/drawing/view/_hidden_line.py:_build_face_index`. Today it's positional pairing. D3 replaces it with **attribute-based matching**:

1. For each OCC face in the compound, compute attributes:
   - Surface kind (Plane / Cylinder / Cone / Sphere / Torus / Bezier / BSpline)
   - For Plane: normal vector + a point on the plane
   - For Cylinder: axis (point + direction) + radius
   - For Cone: apex + axis + half-angle
   - Bounding box (3D)
2. For each NamedFace, derive the **expected attributes** from its identifier and the part's feature tree:
   - `*.top` / `*.bottom` from an extrude: planar, normal = ±extrude_axis, position = base_plane ± thickness
   - `*.lateral` from a revolve: rotational surface around the revolve axis
   - `*.wall` from a cut_extrude with circular profile: cylinder with axis = cut direction, radius = profile radius
   - `*.side_N` from an extrude with polyline profile: planar, normal perpendicular to extrude axis
3. Match: for each NamedFace, find the OCC face whose attributes best match. Score is a weighted sum (surface kind has to match; position + axis differences add to the score). Best-scoring OCC face wins, with first-match-wins for ties (deterministic).
4. Unmatched NamedFaces stay unbound (graceful-degradation in the SVG backend already handles this).

The expected-attribute derivation lives in `kenforma/drawing/binding/` — a new submodule. ~250 lines for the four feature kinds D1 currently propagates (extrude, revolve, cut_extrude, sweep). Pattern instances inherit their source's attributes plus the pattern's translation offset.

This is Option Y from the kickoff: heuristic matching contained in drawings/, no D1 changes. Cleaner Option Z (D1 records expected-attribute objects per NamedFace) is the long-term answer; we can adopt it later by moving the attribute-derivation code from `binding/` into D1's propagation step. The interface to `_build_face_index` stays the same.

### D-7. NamedEdge population from OCC

Since NamedEdge is derived (not propagated), it's populated when the user first asks for `face.edges`. The implementation walks the OCC face's wires via `TopExp_Explorer(face, TopAbs_EDGE)` and constructs a `NamedEdge` per OCC edge. The identifier is `f'{face.identifier}.edge_{i}'` in OCC traversal order. Cached on the face object after first access.

`NamedEdge.start` / `.end` / `.midpoint` come from `BRepAdaptor_Curve(edge)` — first parameter, last parameter, mid-parameter. They're returned as plain 3D tuples for simplicity; the `ViewPoint` resolution machinery extends to accept them.

### D-8. Dimension types: data model + render method per type

Five new types in `kenforma/drawing/annotation/`:

- `RadialDimension` — radius of a curved feature (arc, circle, cylinder). Renders as `R 9.525` with a leader from inside or outside the arc to the value.
- `DiametralDimension` — diameter of a hole or cylinder. Renders as `⌀ 9.525 ±0.005` with a leader through the center.
- `AngularDimension` — angle between two intersecting lines or faces. Renders as `45°` with arrowheads on an arc.
- `OrdinateDimension` — distance from a datum to a feature, displayed as a single number near the feature. Multiple ordinates from one datum share the datum origin marker.
- `BaselineDimension` — like ordinate but each dimension has its own leader from a common baseline. Cluttered but common in older drawings.

Each is an `Annotation` subclass with a `render(backend, drawing)` method. The SVG backend gains corresponding emit helpers; the PDF backend mirrors them.

---

## Data model deltas

### `kenforma.geometry.edge` — new module

```python
@dataclass(frozen=True)
class NamedEdge:
    identifier: str                   # e.g. 'Boss1.top.edge_0'
    parent_face: NamedFace            # the face this edge belongs to

    # Lazy: populated from OCC on first access
    _start: Optional[tuple] = None    # 3D point
    _end:   Optional[tuple] = None
    _midpoint: Optional[tuple] = None
    _length: Optional[float] = None

    @property
    def start(self) -> tuple: ...
    @property
    def end(self) -> tuple: ...
    @property
    def midpoint(self) -> tuple: ...
    @property
    def length(self) -> float: ...
```

`NamedFace.edges` is a new lazy property that walks OCC. Both `NamedFace` and `NamedEdge` get hashability via identifier (matching the D1+ NamedFace.__hash__ fix).

### `kenforma.drawing.view.section` — new module

```python
@dataclass
class SectionView(View):
    part:          Part
    cutting_plane: NamedFace          # the face defining the cut
    offset:        float = 0.0        # mm along the plane's outward normal
    projection:    str    = 'front'   # camera orientation
    pos:           tuple  = (0.0, 0.0)
    scale:         Optional[float] = None
```

### `kenforma.drawing.view.detail` — new module

```python
@dataclass
class DetailView(View):
    parent_view: View                 # the view this detail zooms into
    center:      tuple                # (x, y) on the parent view, in mm
    radius:      float                # the circle radius on the parent view
    pos:         tuple                # where the detail circle lands on the sheet
    scale:       float = 2.0          # zoom factor (defaults to 2x)
    label:       str   = 'A'          # the call-out letter ('Detail A', etc.)
```

The parent view emits a circle and a leader to the detail's `pos`; the detail view re-runs HLR with the parent's projector but clipped to the circle.

### `kenforma.drawing.layout.auto` — new module

```python
def standard_layout(drawing: Drawing, name: str) -> tuple[View, ...]:
    """Apply a named layout. Returns the views created."""

# Supported names (D3 ships):
#   'front_only'         — single front view, centered
#   'three_view'         — top + front + right per Y14.3
#   'two_view'           — front + right
#   'iso_with_front'     — iso + front, iso in upper-right
```

The layout function computes view positions from `part.bbox()` (a new accessor on Part) plus sheet usable-area constants.

### `kenforma.drawing.annotation.{radial, diametral, angular, ordinate, baseline}` — five new modules

Each ~150 lines: data model + `_compute_geometry()` + `render()`.

### `kenforma.drawing.backend.pdf` — new module

```python
class PDFBackend(Backend):
    """Render via reportlab. Same Backend hooks; reportlab Canvas
    instead of an SVG string buffer."""
```

Reportlab is a new dependency. Add to `pyproject.toml`'s `dependencies` (already present in `dev` extras for someone? — verify on first commit).

---

## Implementation order

Eleven commits total (this design doc + ten code commits across three threads).

### Thread A — Foundation (~1 week, 4 commits)

**A0** — this design doc.

**A1 — Face-binding by attribute matching.** ✅ Done

What shipped beyond the original scope:

- Investigation (4 spikes, ~1 day): V1 face-matcher spike → bracket
  topology probe → over-extend cut spike → sequential cuts spike.
  Discovered along the way that bracket's missing cylindrical walls
  weren't a binding problem but a **bug in `FeatureEvaluator._extrude`**
  that ignored `params['direction']`. Fixed in commit 5a6b4f0; affects
  any cut_extrude on an offset plane (bracket, b165_flange bolt
  patterns, coffee_mug FingerHole).
- Production code (4 commits, ~700 lines):
  - `kenforma/drawing/binding/` subpackage with `expected.py`,
    `occ_attrs.py`, `match.py`, `__init__.py`
  - `_hidden_line.py:_build_face_index` rewritten to use attribute
    matching instead of positional pairing
  - `_project_face_bboxes` extended with `faces_camera` flag derived
    from face orientation (honoring `TopAbs_REVERSED`)
  - `_bin_polyline_to_face` uses facing as primary tiebreaker
    (visible polylines → camera-facing, hidden → away)
  - None-keyed entries allowed in `face_to_polylines` so the dict
    stays non-empty for parts where the matcher can't bind every
    face (sweep-heavy parts like pipe_reducer)
- Tests: 54 new pure-Python tests (`test_drawing_binding_expected.py`
  + `test_drawing_binding_match.py`) covering identifier decomposition,
  expected-attr derivation per feature kind, pattern transforms,
  scorer thresholds, assignment confidence gating.

Carried into A1-followup (deferred):
- 1-to-many matching for `.lateral` (single NamedFace → multiple
  OCC faces) — needed for polyline-extrude side surfaces
- Per-index `.side_N` position derivation by parsing the sketch
  profile — needed when polyline-extrudes have multiple named sides

Both wait until NamedEdge (A2) ships and we know whether NamedEdge
anchoring obviates the need. Local OCC test suite at A1 closeout:
1466 passing, 6 skipped, 0 failing. Sandbox: 1296 passing.

**A2 — NamedEdge (minimal).** ✅ Done

What shipped:

- ``kenforma/geometry/edge.py`` — ``NamedEdge`` dataclass with
  identifier, parent_face, index, optional cached OCC edge.
  Geometric properties (``start``/``end``/``midpoint``/``length``)
  are lazy — each independently cached, raising a clear
  ``RuntimeError`` if accessed without an OCC edge attached
  (e.g. in a pure-Python test context).
  Identity by identifier alone (same pattern as ``NamedFace``);
  hashable, usable as dict keys and set members.

- ``NamedFace.edges`` lazy property. On first access, walks
  ``self._registry._part`` to find the OCC compound (cached on
  the registry), runs the attribute matcher to find the OCC face
  for this NamedFace, enumerates its edges, sorts by
  lexicographic 3D start point (rounded to 1 µm), wraps each in
  a NamedEdge. Cached on the NamedFace for subsequent accesses.
  Returns a fresh list copy so callers can mutate without
  corrupting the cache. Returns ``[]`` gracefully when the
  registry has no part back-reference (standalone-test context)
  or when OCC isn't available.

- ``FaceRegistry._part`` back-reference. Set by
  ``Part.__init__`` right after constructing the registry.
  Defaults to ``None`` for standalone-test contexts.

- ``OrthographicView._resolve_geom_point`` extended to dispatch
  on ``NamedEdge``. Routes to a new ``_resolve_edge_point`` that
  reads the 3D point from the edge and projects through the same
  ``HLRAlgo_Projector`` HLR uses. Doesn't require HLR to have
  run — edges resolve geometrically, so a dimension can anchor
  to an edge on a face hidden from the camera.

- ``OrthographicView.endpoint`` accepts ``NamedEdge`` with
  ``at ∈ {'start', 'end', 'midpoint'}``. Unknown ``at`` for an
  edge raises ``UnknownEndpointError`` with a NamedEdge-specific
  message.

- ``kenforma.geometry`` package now exports ``NamedEdge``.

Tests: 27 pure-Python tests (``test_geometry_edge.py``) covering
construction, identity, hashability, error paths for missing
OCC edges, cache behavior, dict/set membership, identifier
convention for pattern-instance faces, sorting. 2 more tests in
``test_drawing_view_orthographic.py`` for the ``ViewPoint``
dispatch path.

Suite at A2 closeout: sandbox 1325 passing (was 1296 + 29 new),
7 skipped, 0 failing. Local OCC suite to be verified on Andrew's
machine.

Thread A is complete. A3 was folded into Thread B (β decision —
diametral dimensions in B4 will retire the linear-distance-on-
hole convention anyway, so updating the example .kendraw files
twice would be wasted effort).

### Thread B — Drawing primitives (~2 weeks, 5 commits)

**B1 — Multi-view auto-layout.** ✅ Done
- Uses existing `Part.bbox_si()` (returns metres; converted to mm at the auto-layout boundary). The design doc originally called for a new `Part.bbox()` accessor, but `bbox_si()` already exists, is analytic and OCC-free (by design — used by the GL viewport for cheap camera framing), and is the right thing here. No new accessor added. Caveat: `bbox_si` is approximate (patterns aren't expanded, revolves around non-Z axes slightly over-estimate the axial extent); fine for sheet positioning where we want margin anyway.
- `kenforma/drawing/layout/auto.py` — `standard_layout(drawing, name, part=None)` function plus `Drawing.standard_layout(name, part=None)` convenience method.
- The four named layouts (`front_only`, `two_view`, `three_view`, `iso_with_front`). Y14.3 third-angle alignment for `three_view`: top directly above front (shared centre x), right directly to the right of front (shared centre y).
- `View.move_to(x, y)` on the `View` ABC, returning `self` for chaining.
- Auto-scale fallback (R-B3): a `_fit_cluster` helper takes per-view centroid offsets + sizes, finds the largest scale ≤ 1.0 at which the cluster fits inside `usable_area − margin − title_block_keep_out`, and places the cluster centroid inside the allowable region. `MIN_AUTO_SCALE = 0.05`; below that, `LayoutError` is raised listing the offending view sizes.
- ~470 lines code + 61 tests (`test_drawing_layout_auto.py`).

**B2 — Section views.** ✅ Done
- `SectionView(OrthographicView)` in `kenforma/drawing/view/section.py`. Reuses the full HLR pipeline (face binding, polyline extraction, `endpoint()`) — the only difference is the compound that gets projected.
- OCC half-space clip in `kenforma/drawing/view/_section_cut.py`: `clip_compound_to_half_space` uses `BRepPrimAPI_MakeHalfSpace` + `BRepAlgoAPI_Common`. Cut-face identification is plane-coincidence-based (planar surfaces with normals collinear to the cutting plane, lying on it within 1µm tolerance), NOT `BRepAlgoAPI.Modified()`-based — robust across pythonocc versions.
- Hatching is a SectionView attribute (`hatch_enabled`, `hatch_angle_deg`, `hatch_spacing_mm`), uniform across all cut faces in one section. No `RegionHatch` Annotation type for B2; the design discussion concluded that 95% of users want ISO-standard 45°/2mm and per-face control can be added later as a clean refactor if anyone needs it.
- Pure-Python hatching generator in `kenforma/drawing/view/_hatching.py` — scan-line polygon clipping; supports any angle, any spacing, handles concave polygons via even-odd rule. Does NOT support polygons with holes (B2-followup if it bites).
- SVG backend dispatches on `isinstance(view, SectionView)` in `render_view`; emits a `<g class="hatching">` inside the view group after the standard HLR categories.
- Hatching density is scale-invariant: spacing is interpreted in drawing-mm, the renderer divides by view scale to get the right view-frame spacing before calling the generator. So a half-scale section gets visually denser hatching relative to the geometry, per engineering convention.
- ~700 lines code + 52 tests (43 pure-Python + 9 OCC-gated roundtrip).
- **UI-backlog overlap note**: `clip_compound_to_half_space` is exactly the machinery needed by `docs/ui-backlog.md`#1 (3D-viewport interactive section view). A future UI implementation should consume that function directly rather than duplicating the OCC plumbing.

**B3 — Detail views.** ✅ Done
- `DetailView(OrthographicView)` in `kenforma/drawing/view/detail.py`. Symbolic-first: takes 3D part-coordinate `center_3d` and `radius_3d` (mm, matching the drawing pipeline convention) rather than 2D parent-view coordinates. Survives parent-view moves; the same DetailView can be referenced by callouts on multiple parent views if useful.
- OCC cylinder clip in `kenforma/drawing/view/_detail_clip.py`: `clip_compound_to_cylinder` uses `BRepPrimAPI_MakeCylinder` + `BRepAlgoAPI_Common`. The cylinder runs along the look direction (so the cross-section matches the magnification circle on the parent view) and is finite (default ±1000 mm half-length, way past any reasonable part).
- `DetailCallout(Annotation)` in `kenforma/drawing/annotation/detail_callout.py`. Per the B2 design precedent, callout creation is explicit: the user constructs `DetailCallout(detail_view=detail, parent_view=front, label='A')` and adds it via `d.annotate(...)`. No auto-creation. Y14.3 mandates the pairing; a future `kenforma check-drawing` linter could flag any DetailView without a matching callout.
- The callout renders a thin circle on the parent view at the projection of `detail_view.center_3d`, with radius `detail.radius_3d × parent.scale`, plus a leader line and "DETAIL X" text. Coordinates are computed at render time so the callout follows the detail's 3D centre wherever part edits move it.
- Ride-along fix: corrected a latent `effective_look_dir()` call (it's a `@property`, not a method) in `OrthographicView._resolve_edge_point`. No current test exercised this OCC path, but NamedEdge resolution work in B4+ would have hit a `TypeError`.
- ~620 lines code + 36 tests (24 pure-Python + 12 OCC-gated, including the cylinder-clip roundtrip and the callout's OCC-dependent projection helper).
- **No UI-backlog overlap this time** — detail views don't share machinery with anything in the UI backlog.

**B4 — Radial + Diametral dimensions.** ✅ Done
- `RadialDimension` (R prefix, shows radius) and `DiametralDimension` (⌀ prefix, shows 2×radius) in `kenforma/drawing/annotation/radial.py`. Both share a `_CircularDimension` base with leader-form rendering (single leader from `pos` to the circle's edge, arrowhead on the circle, value at the outer end). The through-line form is a B-followup if anyone needs it; leader-form covers every Y14.5 case and is the only form for radius callouts.
- New `ViewCircle` dataclass in `kenforma/drawing/view/orthographic.py` alongside `ViewPoint` — symbolic 2D circle reference, resolved at render time to `(centre, radius)`. Factory: `view.circle(named_face)`. The face's axis must be parallel to the view's look direction (within 0.81°); non-parallel projection is an ellipse and `_resolve_circle` raises `ValueError` rather than silently dimensioning wrong.
- New `_symbols.py` registry in the annotation package: backend-aware glyph lookup for `DIAMETER_SYMBOL` (`'⌀'` for SVG, `r'\diameter'` for LaTeX via `wasysym`) and `RADIUS_PREFIX`. Thread C's LaTeX backend reads the same dict without B-thread changes.
- New `face_to_occ_face: dict[NamedFace, TopoDS_Face]` mapping on `HiddenLineData` — needed by `_resolve_circle` to query cylinder/cone attributes from OCC's adaptor surface. Populated alongside `face_to_polylines` in `_extract_and_bind`; no behavior change for existing consumers.
- **A3 deferred work folded in**: `drawings/bracket.kendraw` updated to use 2 LinearDimensions (pattern span + adjacent-hole spacing) + 4 DiametralDimensions (⌀.375 callout per hole). The semantically-ambiguous linear-distance-on-cylinder-wall-centroid pattern retires. The bracket-specific test in `test_drawing_examples.py` updated to assert 2 linear + 4 circular dimension groups.
- ~570 lines code + 39 tests (34 pure-Python + 5 OCC-gated, including the cylindrical/conical face _resolve_circle path and end-to-end render).
- **Thread C foreshadowing**: the `_symbols.py` registry is the single-source-of-truth for cross-backend glyphs. When the LaTeX backend lands, its preamble builder can scan the registry to collect required `\usepackage{}` lines (just `wasysym` for B4's diameter symbol).

**B5 — Angular + Ordinate + Baseline dimensions.** ✅ Done — closes Thread B
- `AngularDimension` in `kenforma/drawing/annotation/angular.py`. Takes three ViewPoints (`vertex`, `from_`, `to_`) defining two rays. Renders an arc passing through `pos` (the user-specified text location), arrowheads tangent to the arc at both endpoints, extension lines from each ray's defining point, and the angle value with `°` suffix. `pos` picks which of the two sweeps between the rays is drawn: a placement in the reflex sector is drawn and lettered as that reflex (270°, not the complementary 90°). Ordering `from_`/`to_` still picks the arrowhead direction on that arc.
- `OrdinateDimension` in `kenforma/drawing/annotation/ordinate.py`. Y14.5 §1.8.16: numeric value next to a feature, no arrowhead, no dimension line — just a short perpendicular leader from the feature to the value text. Takes `origin` (datum) + `feature` + `axis` (`'x'` or `'y'`). Displayed value is always positive per §1.8.16.2; direction implied by feature location.
- `BaselineDimension` in `kenforma/drawing/annotation/ordinate.py` (shares the datum-origin pattern with Ordinate). Y14.5 §1.8.15: a single dimension in a stacked baseline set. Takes `origin` + `feature` + `axis` + `level` (stack position, 0-indexed). Each level offsets the dimension line by `BASELINE_LEVEL_STEP_MM = 10 mm` further from the baseline.
- Both Ordinate and Baseline take a `ViewPoint` for the origin (passed to every dimension that shares it). Per the B5 design discussion, no separate `DatumOrigin` annotation type — repetition is bounded and a refactor is mechanical if it becomes painful.
- `_symbols.py` extended with `DEGREE_SYMBOL` (SVG: `°`, LaTeX: `^{\circ}` in math mode).
- `_styles.py` extended with `BASELINE_LEVEL_STEP_MM` (10 mm), `ANGULAR_DEFAULT_ARC_MM` (25 mm — not yet consumed; reserved for a future Y14.5-compliant "place arc on the user's chosen side" mode), and `ORDINATE_LEADER_MM` (8 mm).
- ~590 lines code + 44 pure-Python tests (no OCC-gated tests this commit — the three classes' geometry is fully testable via stubbed ViewPoints).
- **Thread B closeout**: every dimension type called for in Phase D3's scope ships. The full inventory: Linear (D2), Radial, Diametral, Angular, Ordinate, Baseline (D3). GD&T (feature control frames, datum-feature symbols) is Phase D5.

### Thread C — PDF backend (~3-4 days, 2 commits)

**C1 — reportlab dependency + minimal PDF.** ✅ Done
- `reportlab>=4.0` added to `setup.py`'s `install_requires` (hard dep, not extras — reportlab is pure-Python with no native deps; making it optional adds cognitive overhead for no real gain).
- `kenforma/drawing/backend/pdf.py` — `PDFBackend(Backend)` implementing the full lifecycle. `begin_drawing` opens a `reportlab.pdfgen.canvas.Canvas` at the sheet's pt dimensions, sets PDF metadata (title, author, subject, creator), then applies `canvas.scale(MM_TO_PT, MM_TO_PT)` so all subsequent draw calls use mm. `render_sheet` draws the outline as a white-filled, black-stroked rectangle. `finalize` calls `showPage()` + `save()`.
- PDF coordinate frame: reportlab's native bottom-left-origin, Y-up matches the engineering convention — no Y-flip transform needed (unlike SVG).
- `render_view`, `render_annotation`, `render_title_block` are no-op stubs in C1; C2 fills them in. Tests verify the no-ops don't crash and produce a valid PDF.
- `get_backend('pdf')` registered alongside `'svg'`. Two existing tests that used `'pdf'` as a "definitely unknown" sentinel were updated to use `'jpeg'` (a name that's unlikely to ever become a real vector backend).
- `SVGBackend.name = 'svg'` added so the cross-backend symbol registry (`_symbols.py`) dispatches correctly. `PDFBackend.name = 'svg'` too — PDF reuses unicode glyphs from the SVG registry since reportlab supports unicode natively, no need for LaTeX-style macros.
- ~190 lines code + 26 tests (registry, helpers, end-to-end PDF generation with `%PDF-` header check and `%%EOF` marker verification, metadata embedding, no-op stub verification).

**C2 — PDF: views, annotations, title block.** ✅ Done — closes Thread C and Phase D3
- `PDFBackend.render_view`: walks `DRAW_ORDER` categories of the view's `HiddenLineData`, applies per-category line widths and dash patterns from `CATEGORY_STYLES`, emits each polyline as a reportlab path under `canvas.saveState/restoreState`. Coordinate transform stack (`translate(pos)`, `scale(view.scale)`, `translate(-bbox_centre)`) mirrors the SVG nested-group transforms. New `_draw_polyline` and `_draw_filled_polygon` helpers in `pdf.py`.
- `PDFBackend.render_annotation`: dispatches to `annotation.render_pdf(backend, drawing)` via `getattr`. Annotations without `render_pdf` are silently skipped (the transition path; all current types implement it).
- `PDFBackend.render_title_block`: replicates the `title_block_y14_1.svg.template` layout via direct reportlab calls — outer frame (insetted by half-stroke same as the sheet outline), 5 internal dividers, 6 text groups with grey labels + black values. Position matches SVG (`width − 180 − margin`, `margin`). PDF's natively-Y-up origin means no scale(1,-1) flip wrapper around text.
- New `kenforma/drawing/annotation/_pdf_helpers.py` with `pdf_draw_line`, `pdf_draw_arrowhead`, `pdf_draw_text` (with `start`/`middle`/`end` anchoring + rotation), `pdf_setup_dimension_style`. Plus font registration: tries DejaVu Sans TTF (broad Unicode coverage including ⌀ U+2300) at common Linux/macOS/Windows paths, falls back to Helvetica if DejaVu unavailable. The registration is module-level via `_register_default_font()` and exposes `_FONT_NAME`/`_BOLD_FONT_NAME`.
- `render_pdf` methods added to each annotation type:
  - `LinearDimension`: shares geometry computation with `render` (the existing `_compute_geometry` helper); new `_emit_dimension_pdf` parallel to `_emit_dimension_svg`.
  - `RadialDimension` / `DiametralDimension`: factored `_resolve(backend, drawing)` to share between SVG and PDF; new `_emit_circular_dimension_pdf` uses leader-line + arrowhead-on-circle-edge + horizontal text.
  - `AngularDimension`: factored `_compute(backend, drawing)` to share the full geometry computation (110 lines); new `_emit_angular_pdf` uses `Canvas.beginPath().arc()` for the arc path emitted as cubic Bézier curves.
  - `OrdinateDimension`: direct `render_pdf` (no factoring since geometry is small); uses pdf primitives for the leader line + value text, no arrowhead.
  - `BaselineDimension`: direct `render_pdf` mirroring `render` but with reportlab primitives. Two extension lines + dim line + 2 arrowheads + centred text.
  - `DetailCallout`: new `_compute_geometry()` factored helper returning `{'circle': (cx,cy,r), 'leader': ..., 'label': ...}`; `render_pdf` uses `Canvas.circle()` (renders as 4 Béziers) + leader line + bold "DETAIL X" label.
- **Font handling note**: Helvetica (reportlab's default) uses WinAnsiEncoding which lacks U+2300 ⌀ (renders as a black square). DejaVu Sans is freely-licensed and ships with most Linux distros and macOS; PDFBackend tries it first and falls back to Helvetica. On systems without DejaVu, the ⌀ glyph won't render correctly — a known limitation worth bundling a TTF in D5+ to fix permanently.
- **PDF stream-decode quirks discovered during testing**:
  - reportlab encodes content streams as ASCII85 + Flate by default; decode requires `ascii85.rstrip(b'~>')` then `zlib.decompress`. The ASCII85 terminator (`~>`) sits directly against `endstream` with no newline.
  - Filled paths use the `f*` operator (fill with even-odd rule), not `f`. Plain `' f'` substring matching gets false positives from `Tf` (set-font).
  - `Canvas.arc()` and `Canvas.circle()` both emit cubic Bézier `c` operators.
- ~870 lines code (PDFBackend additions + _pdf_helpers.py + 6 render_pdf methods + 5 geometry refactors) + 17 new pure-Python tests in `test_drawing_annotation_pdf.py` (one of each dimension type, plus an end-to-end kitchen-sink that exercises all six dispatch arms). Plus 4 new tests in `test_drawing_backend_pdf.py` for render_view + remaining stubs.

### Phase D3 Closeout

All three threads shipped:
- **Thread A** (drawing primitives): A0 + A1 + A2 ✅
- **Thread B** (drawing types): B1 auto-layout, B2 section, B3 detail, B4 radial/diametral, B5 angular/ordinate/baseline ✅
- **Thread C** (PDF backend): C1 skeleton, C2 full rendering ✅

Sandbox suite: **1694 passed, 53 skipped, 0 failing** at C2 commit.
Expected local with OCC: **1758 passing, 6 skipped, 0 failing**.

### Closeout

**D3 closeout** — update `drawings/*.kendraw` to use the full new vocabulary, update `docs/drawings-architecture.md` to mark D3 done, refresh `docs/ui-backlog.md` if anything accumulated.

---

## Risk register

**R-A1. Attribute-based face matching gets confused by non-uniqueness.** Two faces with the same attributes (e.g. four identical bolt-hole walls in a pattern) can't be distinguished by attribute alone. Need position to disambiguate. Pattern instances inherit the source's expected attributes plus a translation offset; we score by attribute match AND position closeness. Validation: bracket's four hole walls (currently the source of binding drift) bind to distinct NamedFaces under A1.

**R-A2. NamedEdge ordering isn't stable across part edits.** If the user edits the part and OCC's wire-traversal-order changes, `face.edges[0]` could refer to a different edge. Mitigation: order edges by start-point in lexicographic 3D coordinates, not by OCC traversal. Deterministic and stable. The user gets `edges[0]` always being "the edge whose start is most negative-X-then-most-negative-Y-then-most-negative-Z" — geometric, not topological.

**R-B1. Section view OCC operations are slow.** `BRepAlgoAPI_Common` is heavier than HLR alone. On the bracket it'll be milliseconds; on a complex assembly it could be seconds per section. Acceptable for D3 — cache on the SectionView after first render, same lazy pattern as `OrthographicView.hidden_line_data()`.

**R-B2. Section hatching is hand-rolled.** Y14.2 specifies diagonal hatch at 45°, line spacing per section size, multiple orientations for adjacent sectioned parts. We ship one default (Y14.2 standard) in D3; user customization is D5+.

**R-B3. Auto-layout collisions with the title block.** If the part's bbox is so large that the three-view layout overlaps the title block in the lower-right, `standard_layout` should detect and either shrink the views (auto-scale) or raise a clear error. Shipping auto-scale: if the views don't fit at 1:1, scale down to fit with 10mm margin everywhere.

**R-B4. Detail views clip the wrong geometry.** The clip region is a 3D cylinder (the parent view's circle extruded along the parent's look-direction). Edges that pass through the cylinder but originate outside it need correct partial-rendering. OCC's `BRepAlgoAPI_Common` again, but the user-visible failure mode is "the detail looks like a sticker, not a cut" — partial edges going off the edge of the circle. Mitigation: detail circle gets a slight inflation (5%) for the clip; the displayed circle is drawn at the user's specified radius.

**R-C1. Reportlab's text rendering differs from SVG's.** A title block that looks right in SVG may overflow in PDF. Mitigation: keep all template-based text (the title block) sized below the slot it lives in by at least 20% so font-metric differences don't push it over. Visual regression tests on the PDF output catch surprises early.

**R-C2. PDF backend's coordinate system disagrees with reportlab's defaults.** Reportlab defaults to 72-DPI points, lower-left origin (matches engineering convention, score one). But text positioning is by baseline, not bbox. The Y-flip outer transform we use for SVG doesn't directly carry over. Mitigation: same `Canvas.translate + scale(1, -1)` pattern, but be deliberate about text — reportlab's text helpers expect un-flipped coordinates, so text goes through a nested re-flip. Same pattern as the SVG title block.

---

## What ships at the end of D3

- `drawings/bracket.kendraw` and `drawings/coffee_mug.kendraw` rewritten to use the new primitives: NamedEdge-anchored linear dimensions, a section view, real diametral dimensions on the holes, a detail view of one of the holes
- Both render to PDF as well as SVG
- A new `drawings/pipe_reducer.kendraw` showing a revolve with diametral + radial dimensions
- All tests green: ~1500 total (D2's 1241 + ~250 new from this phase's tests)
- `docs/drawings-architecture.md` updates Phase D3 to "Done"

## What's deferred to D4+

- Auto-dimensioning (D4)
- GD&T (D5)
- DXF and BOM (D6)
- The proper Option-Z fix where D1 records expected attributes at propagation time (D5+ when GD&T needs richer face semantics anyway)
- Named-edge semantics beyond `edges[i]` indexing (D5+)
- Multi-part assemblies in drawings (D6+)

---

## What needs validation before A1

Two things I want you to push back on if they're wrong:

**Validation V1: The attribute-matcher's confidence on the shipped parts.** Before writing 300 lines of binding/, I'd run a spike that loads each shipped part, derives expected attributes for every NamedFace, extracts attributes from every OCC face, and prints the match scores. If any NamedFace can't find a clear winner (or worse, two NamedFaces tie for the same OCC face), the spike tells us before the production code is built. Estimated 1 day. Want me to write the spike as the literal first action of A1?

**Validation V2: Reportlab is actually the right call.** I'm slightly worried about reportlab's font selection — kenforma's Y14.2 styling is conservative (sans-serif throughout) but professional drawings want specific fonts (often Arial or a CAD-house font). Reportlab embeds fonts only when you explicitly register them; otherwise it substitutes. I'd test this on a sample drawing before committing C1 — about 30 minutes.

Both validations are cheap. Worth doing.
