# Phase D4.2.a — Feature catalog (OCC introspection)

**Status:** Design + initial implementation.
**Scope:** ~1 commit. First commit of D4.2 (deterministic auto-dim).
**Sponsor:** Andrew. The substrate auto-dim rules build on.
**Effort estimate:** 1 commit, ~250 lines code + ~15 tests.

## What this document is

The first commit of D4.2 (deterministic auto-dimensioning). D4.2.a
builds the feature catalog — a structured inventory of "what's on
this part that auto-dim could care about." No dimension generation
yet; that starts at D4.2.b.

The catalog is the data structure D4.2.b/c/d consume to emit
DiametralDimensions (cylindrical features), LinearDimensions (parallel
edge pairs), and BaselineDimensions (hole patterns) respectively.

## Why a separate first commit

The OCC introspection layer is the riskiest piece of D4.2:
- It's the first time auto-dim touches OCC directly
- It needs to handle the named-face → OCC face matching that already
  exists for drawing-binding (`kenforma/drawing/binding/`)
- It groups features by attribute (radius, axis, bbox) which requires
  numerical tolerance decisions

Shipping the catalog as its own commit:
- Lets D4.2.b/c/d be pure-Python rules on top of the catalog (testable
  without OCC in the sandbox)
- Locks in the catalog's data shape before three commits depend on it
- Surfaces OCC-specific bugs in isolation, not entangled with rule-logic
  bugs

## What the catalog contains

```python
@dataclass(frozen=True)
class CylindricalFeature:
    """A cylindrical face on the part — typically a hole wall or
    cylindrical boss. Multiple cylindrical faces with the same radius
    and axis direction are siblings (one feature, one diametral dim)."""
    named_faces: tuple[str, ...]   # face IDs sharing this feature
    radius_mm: float
    axis: tuple[float, float, float]  # unit vector
    centroids: tuple[tuple[float, float, float], ...]  # per-face centroid
    bbox: tuple[float, float, float, float, float, float]  # combined


@dataclass(frozen=True)
class LinearEdgeFeature:
    """A pair of parallel edges or faces on the part — typically the
    'length', 'width', or 'height' of a feature. Identified by
    extreme pairs along each principal axis of the bounding box."""
    named_faces: tuple[str, str]   # the two parallel faces
    axis: Literal['x', 'y', 'z']   # which principal axis they span
    distance_mm: float              # the dimension value


@dataclass(frozen=True)
class HolePattern:
    """A row of cylindrical features along a common axis — e.g. 4 bolt
    holes evenly spaced along X. Becomes a BaselineDimension chain
    in D4.2.d."""
    cylinders: tuple[CylindricalFeature, ...]
    pattern_axis: Literal['x', 'y', 'z']
    spacings_mm: tuple[float, ...]   # distances between consecutive holes


@dataclass(frozen=True)
class FeatureCatalog:
    """The top-level inventory."""
    part_name: str
    cylinders:     tuple[CylindricalFeature, ...]
    linear_edges:  tuple[LinearEdgeFeature, ...]
    hole_patterns: tuple[HolePattern, ...]
    bbox: tuple[float, float, float, float, float, float]
```

## How the catalog gets built

```python
def build_feature_catalog(part: Part) -> FeatureCatalog:
    """
    1. Get the OCC compound (FeatureEvaluator(part).evaluate())
    2. Walk every NamedFace; match each to an OCC face via assign_matches
    3. For each match, call occ_face_attrs to get its kind + parameters
    4. Group cylindrical faces by radius (with tolerance) and axis
    5. Identify parallel face pairs from the bounding box extremes
    6. Identify hole patterns: cylindrical features along a common axis
       with consistent spacing
    7. Pack into a FeatureCatalog and return
    """
```

The function is OCC-only (lives in a path-guarded module). Sandbox
tests use a stub catalog rather than running the catalog builder.

## Numerical tolerance decisions

Three places where numerical equality matters:

1. **Radius matching for cylindrical-feature grouping.** Two faces with
   radius 4.7625 and 4.76250001 are the same hole. Tolerance: 1e-6 mm
   (1 nm; below machining precision by several orders).

2. **Axis-direction matching.** Two faces with parallel axes are the
   same feature even if direction vectors differ in sign. Use
   |dot product| ≥ 0.99999 to test parallelism, ignoring sense.

3. **Hole-pattern detection.** "Evenly spaced" holes have spacings
   that match within 1e-3 mm (1 µm — tighter than typical machined-
   hole position tolerances of ±0.025 mm but loose enough to absorb
   OCC numerical noise).

These tolerances live as named constants in
`kenforma/drawing/autodim/_catalog.py` so they're discoverable and
adjustable.

## Module layout

New package: `kenforma/drawing/autodim/`

```
kenforma/drawing/autodim/
  __init__.py             # public API
  _catalog.py             # FeatureCatalog + build_feature_catalog
  # _rules.py            ← D4.2.b/c/d will add this
  # _layout.py           ← D4.2.e will add this
```

The architecture doc listed these as `intent.py`, `semantic.py`,
`layout.py`, `rubric.py`. Renaming because:
- `intent.py` → `_catalog.py`+ later `_intent.py`: catalog comes first
  as a separate data structure; DimensionIntent is the rule output,
  built from the catalog
- `semantic.py` → `_rules.py`: deterministic rules don't deserve a
  name that implies LLM-semantic-phase work
- `layout.py` stays
- `rubric.py` is D4.3 territory (the AI polish prompt + per-customer
  rules); leave for later

Underscore prefix on `_catalog.py`/`_rules.py`/`_layout.py`: these
are internals consumed by the public `autodim_drawing()` function
in `__init__.py`. The CLI command `kenforma autodim` is the user
entry point.

## What D4.2.a ships

1. `kenforma/drawing/autodim/_catalog.py`:
   - The four dataclasses
   - `build_feature_catalog(part)` — the OCC introspection
   - `_group_cylinders_by_radius(faces, tolerance)` — grouping helper
   - `_identify_linear_edges(part_bbox, planes)` — bbox-axis pair detection
   - `_identify_hole_patterns(cylinders, tolerance)` — pattern detection
   - Tolerance constants: `RADIUS_TOLERANCE_MM`, `AXIS_PARALLEL_DOT`,
     `PATTERN_SPACING_TOLERANCE_MM`

2. `kenforma/drawing/autodim/__init__.py`:
   - Re-exports the dataclasses + `build_feature_catalog`
   - No public function for catalog building yet — that goes through
     `autodim_drawing()` in D4.2.e

3. Tests:
   - **Pure-Python** (~10 tests) on the grouping/detection helpers
     using synthetic input dicts (no OCC needed). Covers radius
     grouping, axis-parallelism detection, hole-pattern detection.
   - **OCC-gated** (~5 tests) that build a catalog from a real Part
     (the bracket fixture works — 4 holes, bounding box). Marked
     `@pytest.mark.skipif(not OCC_AVAILABLE)` per the existing
     pattern.

## What D4.2.a does NOT ship

- No DimensionIntent (D4.2.b)
- No `kenforma autodim` CLI (D4.2.e)
- No rule logic (D4.2.b/c/d)
- No layout algorithm (D4.2.e)
- No public CLI surface — the catalog is internal until D4.2.e
- No AI integration (D4.3)

## Design tradeoffs flagged for review

### A. Catalog as a snapshot, not a live view (locked)

The catalog is built once from a Part snapshot. If the Part is
modified after the catalog is built, the catalog is stale. Auto-dim
operates on the snapshot.

This avoids the complexity of "what if the part changed between
intent generation and dimension emission" and keeps the catalog
immutable (frozen dataclasses). The cost is a re-build on every
auto-dim invocation — but auto-dim is interactive, not in a hot
loop.

### B. Cylindrical grouping ignores axial position (locked)

Two cylinders with the same radius and parallel axes are grouped
even if they're at different Z positions on the part. That's the
right thing for "all 4 bolt holes are ⌀9.525" — but it means a
through-hole AND a counterbore at the same XY get grouped as one
feature.

The counterbore case is solved at the next level (the hole-pattern
detector groups by XY, the cylindrical-feature grouping by radius).
A hole + counterbore is *two* cylindrical features sharing a
position but not a radius.

If this proves too aggressive in practice (e.g. the bracket's 4
holes get merged with some unrelated cylindrical boss), D4.2.b's
rule logic can refine.

### C. Hole patterns are 1D only ~~(locked for now)~~ — unlocked 2026-09-08

D4.2.a detects holes arrayed along a single axis (4 in a row). It
does NOT detect 2D grids of holes (a 4x2 fastener pattern). ~~2D
patterns become two 1D patterns plus the user noticing.~~

**That last sentence was wrong, and it is corrected here rather than
quietly dropped, because it describes a graceful degradation that
never happened.** `_identify_hole_patterns` tests each principal axis
by requiring the other two to be constant; on a grid the X test is
defeated by the Y spread and the Y test by the X spread, so **every**
axis is rejected and a 4×2 pattern reached the drawing with *no*
pattern at all — a diametral callout reading `8× ⌀9.525` and not one
dimension locating any of the eight. Measured by running the detector,
and pinned by `TestTheGapThisCloses` in
`tests/test_drawing_autodim_hole_grids.py`.

**Now built.** `HoleGrid` and `_identify_hole_grids` do the axis
pairing this section describes: the third axis must be constant, both
paired axes must carry two or more distinct coordinates, and the
centroids must be exactly the lattice — as many holes as cells, each
cell used once. A bolt circle, a staggered array and a lattice with a
corner missing are all refused by that last test, and should be: none
of them is dimensioned the way a rectangular pattern is.

**No third rule was written.** Y14.5 dimensions a rectangular pattern
by locating one corner hole and giving one row's and one column's
spacings; the rest is implied. That is two baseline chains from a
shared origin, which is already what `baseline_rule` and
`pattern_position_rule` emit for a plain row — so a grid is
*decomposed* into two `HolePattern`s and the existing rules dimension
it without knowing grids exist. The one thing they had to be told is
`grid_role`: both halves anchor the same origin hole, so locating it
twice would be the redundant dimension the convention forbids, and the
column half's position dims are skipped. The alternative, a rule that
walked a `HoleGrid` and emitted its own dimensions, would have been a
second copy of the chain and position logic free to disagree with the
first about levels, view choice and tolerances.

### D. Conical features deferred (locked)

Cones are real (countersunk holes, drafted bosses) but D4.2's
rule set doesn't dimension them. The catalog could record them
but doesn't yet — `occ_face_attrs` returns `'cone'` with apex +
axis + half_angle, which would slot into a `ConicalFeature`
dataclass when D4.2 (or later) adds rule logic for cones.

For D4.2.a we skip cones with a comment marker so the catalog
builder doesn't trip on them.

## Tests

Pure-Python (no OCC):

1. `test_group_cylinders_by_radius_singletons` — 3 cylinders with
   different radii → 3 groups of 1.
2. `test_group_cylinders_by_radius_duplicates` — 4 cylinders, all
   radius 4.7625 → 1 group of 4.
3. `test_group_cylinders_within_tolerance` — radii 4.7625 and
   4.7625001 group together; 4.7625 and 4.8 don't.
4. `test_group_cylinders_different_axes_split` — same radius,
   perpendicular axes → 2 groups.
5. `test_axis_parallel_detects_same_direction` — (1,0,0) and (1,0,0)
   parallel.
6. `test_axis_parallel_detects_opposite_direction` — (1,0,0) and
   (-1,0,0) parallel (sense-agnostic).
7. `test_axis_parallel_rejects_perpendicular` — (1,0,0) and (0,1,0)
   NOT parallel.
8. `test_pattern_detection_4_aligned_holes` — 4 cylinders along X
   at regular spacing → 1 pattern with 3 spacings.
9. `test_pattern_detection_uneven_spacing_not_a_pattern` — 4 holes
   with irregular spacings → no pattern detected (returns the
   group with no pattern label).
10. `test_pattern_detection_2_holes_minimum` — 1 hole alone is not
    a pattern; 2 holes count.

OCC-gated (using the bracket fixture):

11. `test_catalog_from_bracket` — bracket part → 4 cylinders, 1
    pattern, 3 linear edges (bounding box).
12. `test_catalog_radii_correct` — bracket part → all cylinder
    radii equal ⌀9.525/2 = 4.7625 mm.
13. `test_catalog_hole_pattern_axis_correct` — bracket's 4 holes
    are aligned along X (or Y depending on orientation).
14. `test_catalog_part_name_preserved` — `catalog.part_name == part.name`.
15. `test_catalog_bbox_matches_part` — catalog.bbox matches the
    part's overall bbox within tolerance.

## What follows D4.2.a

- D4.2.b — DiametralDimension rule. Walks the catalog's cylinders;
  emits one DimensionIntent per unique cylindrical feature with a
  representative face and a suggested `pos`.
- D4.2.c — LinearDimension rule. Walks linear_edges; emits one
  DimensionIntent per bounding-box axis.
- D4.2.d — BaselineDimension rule. Walks hole_patterns; emits a
  chain of DimensionIntents per pattern.
- D4.2.e — Layout + `kenforma autodim` CLI. Takes the
  DimensionIntents, places them by the grid algorithm, prints
  the Python snippet to stdout.

After D4.2.e the deterministic phase is done. D4.3 layers the AI
polish on top.
