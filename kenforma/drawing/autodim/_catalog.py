"""
kenforma.drawing.autodim._catalog
=================================
Feature catalog — the substrate D4.2's auto-dimensioning rules build
on. ``build_feature_catalog(part)`` walks every NamedFace on a Part,
asks OCC what each face is (plane / cylinder / cone / ...), and
groups the results into a structured inventory.

Output shape::

    FeatureCatalog(
        part_name='bracket',
        cylinders=(CylindricalFeature(...), CylindricalFeature(...), ...),
        linear_edges=(LinearEdgeFeature(axis='x', distance_mm=152.4, ...),
                       LinearEdgeFeature(axis='y', distance_mm=76.2, ...)),
        hole_patterns=(HolePattern(cylinders=(...), pattern_axis='x', ...),),
        bbox=(x0, y0, z0, x1, y1, z1),
    )

The catalog is consumed by:
  - ``_rules.py`` (D4.2.b/c/d) which emits DimensionIntents
  - ``_layout.py`` (D4.2.e) which places dimensions on the sheet

The catalog itself doesn't emit dimensions or render anything.

See ``docs/phase-d4-2-a-feature-catalog-design.md`` for the rationale
behind grouping decisions, tolerances, and module structure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, Optional

if TYPE_CHECKING:
    from kenforma.part import Part


# ── Tolerance constants ───────────────────────────────────────────────────────

#: Radii within this tolerance group as the same cylindrical feature.
#: 1 nm — well below machining precision (typical ±0.025 mm) but loose
#: enough to absorb OCC numerical noise from the boolean engine.
RADIUS_TOLERANCE_MM: float = 1e-6

#: Two axis-direction vectors are parallel if |dot product| >= this.
#: 0.99999 ≈ 0.26° angular tolerance — tight enough to distinguish
#: intentionally-non-parallel features (≥1° angular intent), loose
#: enough to absorb floating-point drift.
AXIS_PARALLEL_DOT: float = 0.99999

#: Hole pattern spacings within this tolerance count as "evenly spaced".
#: 1 µm is tighter than typical machined-hole position tolerances
#: (±0.025 mm) but absorbs OCC numerical noise; an actual non-pattern
#: layout differs from a pattern by much more than 1 µm anyway.
PATTERN_SPACING_TOLERANCE_MM: float = 1e-3

#: Minimum number of cylinders along an axis to count as a pattern.
#: 1 isolated hole isn't a pattern; 2 is the start of one (and gets a
#: single BaselineDimension); 3+ gets a chain.
PATTERN_MIN_HOLES: int = 2


# ── Catalog dataclasses ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class CylindricalFeature:
    """A cylindrical face on the part — typically a hole wall or
    cylindrical boss. Multiple cylindrical faces with the same radius
    and parallel axes are grouped here as siblings — one feature, one
    diametral dim with a note like '4× ⌀9.525'.

    The ``named_faces`` tuple is sorted alphabetically by face ID so
    the same physical feature yields the same catalog entry across
    runs (stability for the AI prompt cache).
    """
    named_faces: tuple    # tuple[str, ...] of NamedFace identifiers
    radius_mm: float
    axis:      tuple      # (ax, ay, az) unit vector
    centroids: tuple      # tuple[tuple[float, float, float], ...] per face
    bbox:      tuple      # (x0,y0,z0,x1,y1,z1) of the combined feature

    @property
    def count(self) -> int:
        """Number of physical cylindrical faces in this feature."""
        return len(self.named_faces)

    @property
    def representative_face(self) -> str:
        """The face ID auto-dim should use as the dimension anchor.
        Always the alphabetically-first ID for deterministic output."""
        return self.named_faces[0]


@dataclass(frozen=True)
class LinearEdgeFeature:
    """A pair of parallel faces spanning one principal axis of the
    part's bounding box. Typically the 'length', 'width', or 'height'
    of the overall part — the dimensions a fabricator wants stamped
    on the drawing first.

    Identified by walking the planar faces and finding extreme pairs
    along each axis (the two faces with the most-positive and
    most-negative normal components along that axis).

    Two flavours, distinguished by ``dimensionable``:

    - **Dimensionable** (``dimensionable=True``): both bounding faces
      are addressable through NamedFace identifiers. ``named_faces``
      is a tuple ``(geometric_low, geometric_high)``, sorted by
      GEOMETRIC position along the axis (NOT alphabetical). The
      face at the smaller axis-projection comes first. This lets
      downstream rules like ``pattern_position_rule`` pick the side
      closest to a low-projection feature (e.g. the first hole in a
      pattern) by indexing ``[0]``. D4.2.c's rule code can emit a
      real ``LinearDimension`` against these.

    - **Unaddressable** (``dimensionable=False``): the part has the
      geometry — OCC sees the planar faces — but the named-face
      inventory doesn't address them. ``named_faces`` is ``None``.
      D4.2.c reports these as info notes without emitting a dim.

    Why both flavours: a typical production part can have 80% of its
    important dimensions addressable through named faces and 20%
    not. Auto-dim should surface both — dimension what it can,
    report what it can't, never silently lose geometry.

    Geometric vs alphabetical ordering: before the geometric-side-
    selection refinement (post-Arc-2), ``named_faces`` was sorted
    alphabetically by face_id. That broke pattern_position_rule's
    "pick the geometrically-nearer side" logic when alphabetical
    order ≠ geometric order (e.g. Boss1.side_1 alphabetically before
    Boss1.side_3 but geometrically at the OPPOSITE end of an
    X-axis pattern). Geometric ordering is the right invariant.
    """
    named_faces:   Optional[tuple]   # (face_id_low_geometric, face_id_high_geometric) or None
    axis:          str               # 'x' / 'y' / 'z'
    distance_mm:   float
    dimensionable: bool = True       # default True for backward compat


#: Two centroids whose coordinate along an axis differ by less than
#: this are on the same grid row (or column). The 1D detector's own
#: off-axis test uses the same number by the same reasoning: a
#: fabricated hole pattern's rows are millimetres apart, and anything
#: this close is OCC arithmetic rather than a second row.
GRID_COINCIDENCE_TOL_MM: float = PATTERN_SPACING_TOLERANCE_MM * 10

#: A grid needs at least two rows and two columns. One of either is a
#: 1D pattern, which ``_identify_hole_patterns`` already handles and
#: which must not also be reported as a degenerate grid.
GRID_MIN_PER_AXIS: int = 2


@dataclass(frozen=True)
class HolePattern:
    """A row of cylindrical features along a common axis — e.g. 4 bolt
    holes evenly spaced along X. Becomes a BaselineDimension chain
    in D4.2.d.

    The ``cylinders`` tuple is sorted by position along ``pattern_axis``
    so spacings is straightforward to compute and the leftmost (or
    bottom-most) hole is the natural baseline origin.

    ``grid_role`` is empty for a pattern the part actually contains as
    a row of holes. A 2D grid is carried as **two** of these — one
    along each of its axes, sharing their origin hole — and they are
    marked ``'row'`` and ``'column'`` so a rule can tell that the two
    describe one feature between them. The only rule that has to care
    is ``pattern_position_rule``: both halves anchor the same origin
    hole, so locating it twice would be the redundant dimension Y14.5
    forbids. See ``_identify_hole_grids``.
    """
    cylinders:    tuple    # tuple[CylindricalFeature, ...]
    pattern_axis: str      # 'x' / 'y' / 'z'
    spacings_mm:  tuple    # tuple[float, ...] — distances between consecutive holes
    grid_role:    str = ''  # '' | 'row' | 'column'

    @property
    def count(self) -> int:
        """Total number of holes in this pattern (sum of underlying
        cylinder groups' face counts). For the bracket: 4 identical
        holes grouped into one CylindricalFeature → count=4.

        NOT len(self.cylinders) — that's the number of distinct
        radius/axis groups, which is almost always 1 for a single
        hole pattern. The hole-count is what auto-dim's baseline
        rule cares about (3 spacings → 3 baseline dims, 4 holes
        total)."""
        return sum(c.count for c in self.cylinders)

    @property
    def is_evenly_spaced(self) -> bool:
        """True if all spacings are equal within
        ``PATTERN_SPACING_TOLERANCE_MM``."""
        if len(self.spacings_mm) < 2:
            return True    # 2 holes = 1 spacing = trivially "even"
        first = self.spacings_mm[0]
        return all(
            abs(s - first) < PATTERN_SPACING_TOLERANCE_MM
            for s in self.spacings_mm
        )


@dataclass(frozen=True)
class HoleGrid:
    """A rectangular 2D array of holes — a 4×2 fastener pattern.

    The thing D4.2.a's design doc §C locked out and said "worth doing
    eventually". What that section got wrong, checked by running the
    detector rather than reading it, is the consequence: it says a 2D
    pattern "becomes two 1D patterns plus the user noticing", and it
    does not. ``_identify_hole_patterns`` rejects every principal axis
    for a grid, because the off-axis spread test that makes a row a row
    fails on both axes at once. So a 4×2 bolt pattern came out of the
    catalog with **no pattern at all** — a diametral callout saying
    ``8× ⌀9.525`` and not one dimension locating any of them.

    Held as its own record rather than only as the two patterns it
    decomposes into, because "a 4×2 grid" is what a reader and the AI
    prompt want to be told, and because a later repeated-spacing
    callout (``3× 20 = 60``) needs the counts.

    ``axes`` is ordered and canonical — ``('x', 'y')``, never
    ``('y', 'x')`` — so one physical grid has one description.
    ``spacings_mm`` is a 2-tuple of tuples, one per axis in the same
    order. ``origin`` is the lattice corner lowest along both axes: the
    hole the two baseline chains share.
    """
    cylinders:   tuple   # tuple[CylindricalFeature, ...]
    axes:        tuple   # ('x', 'y') — canonical order
    counts:      tuple   # (n_along_axes[0], n_along_axes[1])
    spacings_mm: tuple   # (spacings along axes[0], spacings along axes[1])
    origin:      tuple   # (x, y, z) of the shared corner hole

    @property
    def count(self) -> int:
        """Total holes in the grid — the product of its two counts."""
        return self.counts[0] * self.counts[1]

    def __str__(self) -> str:
        return (f'{self.counts[0]}×{self.counts[1]} grid on '
                f'{self.axes[0].upper()}{self.axes[1].upper()}')


@dataclass(frozen=True)
class FeatureCatalog:
    """The top-level inventory — all features auto-dim cares about."""
    part_name:     str
    cylinders:     tuple    # tuple[CylindricalFeature, ...]
    linear_edges:  tuple    # tuple[LinearEdgeFeature, ...]
    hole_patterns: tuple    # tuple[HolePattern, ...]
    bbox:          tuple    # (x0,y0,z0,x1,y1,z1)
    hole_grids:    tuple = ()   # tuple[HoleGrid, ...]


# ── Public catalog builder ────────────────────────────────────────────────────

def build_feature_catalog(part: 'Part') -> FeatureCatalog:
    """Walk a Part's named faces, classify each via OCC, and return a
    structured catalog.

    Returns
    -------
    FeatureCatalog
        The full inventory. Empty tuples for any category absent on
        the part (e.g. a part with no cylindrical faces gets
        ``cylinders=()``).

    Raises
    ------
    ImportError
        If OCC isn't available. Auto-dim is OCC-dependent; this isn't
        a graceful fallback case (unlike rendering, which can degrade
        to no-OCC for some paths). Users in sandbox mode see a clear
        error.

    Notes
    -----
    The catalog is a *snapshot* — built once from the Part's state at
    call time. Modifying the Part after building doesn't update the
    catalog. Re-build to refresh.
    """
    # OCC imports inside the function so module import works without OCC.
    from kenforma.export.step import FeatureEvaluator
    from kenforma.drawing.binding import expected_attrs, assign_matches
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods

    # Build the OCC compound once (cached on the registry for downstream
    # uses like view rendering).
    registry = part._registry if hasattr(part, '_registry') else None
    compound = None
    if registry is not None:
        compound = getattr(registry, '_cached_compound', None)
    if compound is None:
        compound, _ = FeatureEvaluator(part, posed=False).evaluate()
        if registry is not None:
            registry._cached_compound = compound

    # Enumerate every OCC face on the compound.
    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    # Match every NamedFace to an OCC face. Reuses the binding pipeline
    # the drawing code already uses for view-rendering anchors.
    named_faces = list(part.named_faces())
    if not named_faces:
        # Part has no named faces — return an empty catalog.
        return FeatureCatalog(
            part_name=part.name,
            cylinders=(), linear_edges=(), hole_patterns=(),
            bbox=_compound_bbox(compound),
        )

    nf_with_exp    = [(nf, expected_attrs(nf, part)) for nf in named_faces]
    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    assignments    = assign_matches(nf_with_exp, occ_with_attrs)

    # Per-NamedFace: kind + parameters. Skip faces that didn't get a
    # match (the binding matcher reports those as None — typically
    # already-removed faces or topology-only references).
    classified: list = []  # list of (named_face_id, attrs)
    for nf in named_faces:
        if nf not in assignments:
            continue
        occ_face = assignments[nf]
        attrs = occ_face_attrs(occ_face)
        classified.append((nf.display_name, attrs))

    # Group cylindrical faces (named only — anonymous cylinders are rare
    # in practice and need a NamedFace anchor for the diametral dim
    # leader anyway).
    cyl_attrs = [(fid, a) for fid, a in classified if a.get('kind') == 'cylinder']
    cylinders = _group_cylinders_by_radius(cyl_attrs)

    # Identify linear-edge pairs. Walk BOTH named planar faces AND
    # OCC planar faces that no NamedFace matched. The latter contribute
    # to extreme-projection identification but produce LinearEdgeFeatures
    # with dimensionable=False — D4.2.c will report them to the user
    # rather than emit real LinearDimensions. This handles the common
    # case where the part has real lateral geometry but the named-face
    # matcher hasn't learned to predict per-side attrs yet (see Arc A
    # commit message in scripts/diagnose_autodim_catalog.py history).
    plane_attrs = [(fid, a) for fid, a in classified if a.get('kind') == 'plane']
    matched_occ_ids = set(id(f) for f in assignments.values())
    unnamed_plane_attrs = []
    for f in occ_faces:
        if id(f) in matched_occ_ids:
            continue
        attrs = occ_face_attrs(f)
        if attrs.get('kind') == 'plane':
            unnamed_plane_attrs.append((None, attrs))
    linear_edges = _identify_linear_edges(plane_attrs, unnamed_plane_attrs)

    # Identify hole patterns among the cylindrical features, then the
    # 2D grids. The two are disjoint by construction and not by
    # bookkeeping: a grid needs two or more distinct coordinates on
    # both of its axes, and a row has one on its off-axis, so neither
    # detector can claim the other's holes. Asserted in
    # ``tests/test_drawing_autodim_hole_grids.py`` rather than left as a
    # comment, because a redundant dimension is exactly what a rule
    # would emit if it stopped being true.
    hole_patterns = list(_identify_hole_patterns(
        cylinders, hole_faces=_wizard_bore_face_names(part)))
    hole_grids, grid_patterns = _identify_hole_grids(cylinders)
    hole_patterns.extend(grid_patterns)

    return FeatureCatalog(
        part_name=part.name,
        cylinders=tuple(cylinders),
        linear_edges=tuple(linear_edges),
        hole_patterns=tuple(hole_patterns),
        bbox=_compound_bbox(compound),
        hole_grids=hole_grids,
    )


# ── Internal helpers (OCC-free, pure-Python testable) ─────────────────────────

def _group_cylinders_by_radius(
    cyl_attrs: list,
    radius_tol: float = RADIUS_TOLERANCE_MM,
    parallel_dot: float = AXIS_PARALLEL_DOT,
) -> list:
    """Group cylindrical face attrs by radius AND parallel axis.

    Parameters
    ----------
    cyl_attrs
        ``list[tuple[face_id, attrs_dict]]`` — one entry per cylindrical
        OCC face. attrs_dict must contain 'radius', 'axis', 'point',
        and 'bbox' per ``occ_face_attrs`` output for cylinders.
    radius_tol
        Maximum radius difference for two faces to group as one feature.
    parallel_dot
        Axis-parallelism threshold (|dot| >= this counts as parallel).

    Returns
    -------
    list[CylindricalFeature]
        One entry per unique (radius, axis-direction) group.
    """
    groups: list = []   # list of (radius, axis_unit, [(fid, attrs), ...])

    for fid, attrs in cyl_attrs:
        r = attrs['radius']
        axis_vec = _normalize(attrs.get('axis', (0, 0, 1)))
        placed = False
        for i, (gr, ga, members) in enumerate(groups):
            if (abs(r - gr) < radius_tol
                    and _axes_parallel(axis_vec, ga, parallel_dot)):
                members.append((fid, attrs))
                placed = True
                break
        if not placed:
            groups.append((r, axis_vec, [(fid, attrs)]))

    # Convert each group into a CylindricalFeature.
    features: list = []
    for radius, axis_vec, members in groups:
        members.sort(key=lambda m: m[0])  # sort by face_id for stability
        face_ids  = tuple(m[0] for m in members)
        centroids = tuple(m[1].get('point', (0, 0, 0)) for m in members)
        bbox = _combine_bboxes([m[1].get('bbox') for m in members])
        features.append(CylindricalFeature(
            named_faces=face_ids,
            radius_mm=radius,
            axis=axis_vec,
            centroids=centroids,
            bbox=bbox,
        ))
    return features


def _identify_linear_edges(plane_attrs: list,
                            unnamed_plane_attrs: list = None) -> list:
    """Identify parallel-face pairs spanning each principal axis of
    the part's bounding box.

    Parameters
    ----------
    plane_attrs
        ``list[tuple[face_id, attrs_dict]]`` for planar OCC faces that
        DO have a NamedFace pointing at them.
    unnamed_plane_attrs
        ``list[tuple[None, attrs_dict]]`` for planar OCC faces that
        the binding matcher could NOT pair with any NamedFace. Pass
        ``None`` or empty list if all relevant planar faces are
        named. When provided, these participate in the
        extreme-projection search alongside the named ones, but any
        resulting LinearEdgeFeature whose bounding face was unnamed
        gets ``dimensionable=False`` and ``named_faces=None``.

    For each principal axis (X, Y, Z), find the planar face with the
    most-negative outward normal along that axis and the planar face
    with the most-positive outward normal. Those two faces define
    the bounding-box dimension along that axis.

    Returns at most 3 features (one per principal axis). Each feature
    is dimensionable iff BOTH bounding faces are named.
    """
    # Combine matched + unmatched into one list with a flag.
    # Matched: (face_id, attrs, named=True)
    # Unmatched: (None,   attrs, named=False)
    candidates: list = [(fid, a, True) for fid, a in plane_attrs]
    if unnamed_plane_attrs:
        candidates.extend(
            (None, a, False) for _, a in unnamed_plane_attrs
        )

    edges: list = []
    for axis_name, axis_vec in (('x', (1, 0, 0)),
                                 ('y', (0, 1, 0)),
                                 ('z', (0, 0, 1))):
        positive_match = None     # (face_id_or_None, projection, named)
        negative_match = None
        for fid, attrs, named in candidates:
            normal = attrs.get('normal', (0, 0, 0))
            point = attrs.get('point', (0, 0, 0))
            d = _dot(normal, axis_vec)
            if d > AXIS_PARALLEL_DOT:
                proj = _dot(point, axis_vec)
                # Prefer a named face over an unnamed one at the same
                # projection: if there's a tie within tolerance, the
                # named candidate wins so the feature is dimensionable.
                if positive_match is None:
                    positive_match = (fid, proj, named)
                elif proj > positive_match[1] + RADIUS_TOLERANCE_MM:
                    positive_match = (fid, proj, named)
                elif (abs(proj - positive_match[1]) < RADIUS_TOLERANCE_MM
                        and named and not positive_match[2]):
                    positive_match = (fid, proj, named)
            elif d < -AXIS_PARALLEL_DOT:
                proj = _dot(point, axis_vec)
                if negative_match is None:
                    negative_match = (fid, proj, named)
                elif proj < negative_match[1] - RADIUS_TOLERANCE_MM:
                    negative_match = (fid, proj, named)
                elif (abs(proj - negative_match[1]) < RADIUS_TOLERANCE_MM
                        and named and not negative_match[2]):
                    negative_match = (fid, proj, named)

        if positive_match is None or negative_match is None:
            continue

        distance = positive_match[1] - negative_match[1]
        # Dimensionable iff both bounding faces are named.
        dimensionable = positive_match[2] and negative_match[2]
        if dimensionable:
            # named_faces is (geometric_low, geometric_high) — the face
            # at the SMALLER axis projection first, larger second. This
            # gives downstream rules (e.g. pattern_position_rule) a
            # canonical way to pick the side closest to a low-projection
            # feature (like a first hole) by indexing [0].
            edges.append(LinearEdgeFeature(
                named_faces=(negative_match[0], positive_match[0]),
                axis=axis_name,
                distance_mm=distance,
                dimensionable=True,
            ))
        else:
            edges.append(LinearEdgeFeature(
                named_faces=None,
                axis=axis_name,
                distance_mm=distance,
                dimensionable=False,
            ))
    return edges


#: The three principal axis pairs, in canonical order. A grid on the
#: XY plane is always ``('x', 'y')``, never the reverse, so one
#: physical grid has one description whatever order the holes arrived
#: in.
_AXIS_PAIRS: tuple = (('x', 'y'), ('x', 'z'), ('y', 'z'))

_AXIS_VECTORS: dict = {'x': (1, 0, 0), 'y': (0, 1, 0), 'z': (0, 0, 1)}


def _cluster_coordinates(values: list, tol: float) -> list:
    """Sorted distinct coordinates, merging any closer together than ``tol``.

    Greedy against the running representative rather than pairwise, so
    a long row of holes cannot chain its way into one cluster: each new
    value is compared to the last value *kept*.
    """
    distinct: list = []
    for value in sorted(values):
        if not distinct or value - distinct[-1] > tol:
            distinct.append(value)
    return distinct


def _nearest_index(value: float, distinct: list, tol: float):
    """Which cluster ``value`` belongs to, or None if it sits between two."""
    for index, candidate in enumerate(distinct):
        if abs(value - candidate) <= tol:
            return index
    return None


def _centroids_coincide(a: tuple, b: tuple, tol: float) -> bool:
    """True when every coordinate of ``a`` and ``b`` is within ``tol``."""
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def _wall_bore_stem(face) -> tuple:
    """``(stem, role)`` for ``H1.wall`` / ``H1.bore``, else ``(None, None)``."""
    text = str(face)
    if text.endswith('.wall'):
        return text[:-len('.wall')], '.wall'
    if text.endswith('.bore'):
        return text[:-len('.bore')], '.bore'
    return None, None


def _one_centroid_per_hole(faces: list, centroids: list, tol: float):
    """One entry per physical hole.

    A wizard hole's ``.wall`` and ``.bore`` are the same cylinder.
    The point stored on ``centroids`` is that cylinder's axis
    placement point, not a surface centroid. Keeping both names
    makes the lattice count disagree with the cell count.

    Two faces collapse only when they are one stem's ``.wall`` and
    ``.bore`` (``H1.wall`` with ``H1.bore``) and those placement
    points lie within ``tol``. Callers pass one cylinder group, so
    the pair has already matched on radius and axis. A different
    stem does not collapse: ``a.wall`` and ``b.wall`` at one point
    stay two entries. The kept name is ``.wall``, because a position
    dimension anchors the circle, not the bore label.
    """
    kept_faces: list = []
    kept_centroids: list = []
    for face, centroid in zip(faces, centroids):
        stem, role = _wall_bore_stem(face)
        match = None
        if stem is not None:
            for index, existing in enumerate(kept_faces):
                other_stem, other_role = _wall_bore_stem(existing)
                if other_stem != stem or other_role == role:
                    continue
                if not _centroids_coincide(centroid, kept_centroids[index], tol):
                    continue
                match = index
                break
        if match is None:
            kept_faces.append(face)
            kept_centroids.append(centroid)
            continue
        if role == '.wall':
            kept_faces[match] = face
    return kept_faces, kept_centroids


def _identify_hole_grids(
    cylinders: list,
    coincidence_tol: float = GRID_COINCIDENCE_TOL_MM,
) -> tuple:
    """Find rectangular 2D hole arrays, and decompose each into the two
    1D patterns that dimension it.

    Returns ``(grids, patterns)``. The patterns are synthetic — a row
    and a column carved out of the real ``CylindricalFeature`` — and
    exist so that ``baseline_rule`` and ``pattern_position_rule``
    dimension a grid **without knowing grids exist**. Y14.5 dimensions a
    rectangular pattern by locating one corner hole and giving one row's
    and one column's spacings; the rest of the array is implied. Two
    baseline chains from a shared origin is exactly that, and it is
    already what those two rules emit for a plain row.

    The alternative — a third rule that walks a ``HoleGrid`` and emits
    its own dimensions — would have been a second copy of the chain and
    position logic, free to disagree with the first about levels, view
    choice and tolerances.

    Detection, per cylinder group and per canonical axis pair:

    1. the third axis must be constant — a grid lies in a plane;
    2. cluster the coordinates along each of the two axes;
    3. require at least ``GRID_MIN_PER_AXIS`` of each, which is what
       keeps a plain row from being reported as an n×1 grid;
    4. require the centroids to be exactly the lattice: as many holes as
       cells, each cell used once. A ring of holes and a staggered
       pattern both fail here, and should — neither is dimensioned by
       two baseline chains. Two named faces of one hole (``.wall`` and
       ``.bore``, same stem) share an axis placement point; they are
       one hole, not two cells.

    First matching pair wins, so a hole array that is somehow a grid on
    two different planes is described once.
    """
    grids: list = []
    patterns: list = []

    for cyl_group in cylinders:
        if cyl_group.count < GRID_MIN_PER_AXIS ** 2:
            continue
        # ``part.hole`` publishes .wall and .bore for one cylinder.
        # Grouping by radius and axis puts both in this feature at one
        # axis placement point. The lattice test counts holes. Counting
        # both faces makes a 2×2 look like eight points on four cells
        # and refuses it, so the sheet gets no baseline chain. Only a
        # same-stem pair collapses, inside this 0.01 mm tolerance.
        faces, centroids = _one_centroid_per_hole(
            list(cyl_group.named_faces), list(cyl_group.centroids),
            coincidence_tol)
        if len(centroids) < GRID_MIN_PER_AXIS ** 2:
            continue

        for axis_a, axis_b in _AXIS_PAIRS:
            third = next(name for name in ('x', 'y', 'z')
                         if name not in (axis_a, axis_b))
            vec_a = _AXIS_VECTORS[axis_a]
            vec_b = _AXIS_VECTORS[axis_b]
            vec_third = _AXIS_VECTORS[third]

            # 1. A grid lies in a plane.
            thirds = [_dot(c, vec_third) for c in centroids]
            if max(thirds) - min(thirds) > coincidence_tol:
                continue

            # 2 and 3. Cluster both axes; both need real extent.
            coords_a = [_dot(c, vec_a) for c in centroids]
            coords_b = [_dot(c, vec_b) for c in centroids]
            distinct_a = _cluster_coordinates(coords_a, coincidence_tol)
            distinct_b = _cluster_coordinates(coords_b, coincidence_tol)
            if (len(distinct_a) < GRID_MIN_PER_AXIS
                    or len(distinct_b) < GRID_MIN_PER_AXIS):
                continue

            # 4. Every cell used exactly once.
            if len(centroids) != len(distinct_a) * len(distinct_b):
                continue
            occupied: dict = {}
            complete = True
            for index, (ca, cb) in enumerate(zip(coords_a, coords_b)):
                ia = _nearest_index(ca, distinct_a, coincidence_tol)
                ib = _nearest_index(cb, distinct_b, coincidence_tol)
                if ia is None or ib is None or (ia, ib) in occupied:
                    complete = False
                    break
                occupied[(ia, ib)] = index
            if not complete or len(occupied) != len(centroids):
                continue

            spacings_a = tuple(distinct_a[i + 1] - distinct_a[i]
                               for i in range(len(distinct_a) - 1))
            spacings_b = tuple(distinct_b[i + 1] - distinct_b[i]
                               for i in range(len(distinct_b) - 1))
            origin = tuple(centroids[occupied[(0, 0)]])

            grids.append(HoleGrid(
                cylinders=(cyl_group,),
                axes=(axis_a, axis_b),
                counts=(len(distinct_a), len(distinct_b)),
                spacings_mm=(spacings_a, spacings_b),
                origin=origin,
            ))

            # The row through the origin and the column through it —
            # the two the drawing dimensions, sharing hole (0, 0).
            row_indices = [occupied[(i, 0)] for i in range(len(distinct_a))]
            col_indices = [occupied[(0, j)] for j in range(len(distinct_b))]
            patterns.append(HolePattern(
                cylinders=(_sub_feature(cyl_group, faces, centroids,
                                        row_indices),),
                pattern_axis=axis_a,
                spacings_mm=spacings_a,
                grid_role='row',
            ))
            patterns.append(HolePattern(
                cylinders=(_sub_feature(cyl_group, faces, centroids,
                                        col_indices),),
                pattern_axis=axis_b,
                spacings_mm=spacings_b,
                grid_role='column',
            ))
            break

    return tuple(grids), tuple(patterns)


def _sub_feature(cyl_group, faces: list, centroids: list,
                 indices: list) -> 'CylindricalFeature':
    """One row or column of a grid, as a ``CylindricalFeature``.

    Carries the parent's radius, axis and bbox — it is the same holes,
    a subset of them — so a rule that reads any of those gets the same
    answer it would have got from the whole group. Only ``named_faces``
    and ``centroids`` are narrowed, which is what makes the baseline
    chain walk one line of holes instead of all of them.
    """
    return CylindricalFeature(
        named_faces=tuple(faces[i] for i in indices),
        radius_mm=cyl_group.radius_mm,
        axis=cyl_group.axis,
        centroids=tuple(centroids[i] for i in indices),
        bbox=cyl_group.bbox,
    )


def _wizard_bore_face_names(part) -> set:
    """``.wall`` / ``.bore`` names of ``part.hole`` bores."""
    from kenforma.drawing.autodim._hole_callout import wizard_bore_face_names
    return wizard_bore_face_names(part)


def _identify_hole_patterns(
    cylinders: list,
    spacing_tol: float = PATTERN_SPACING_TOLERANCE_MM,
    hole_faces=None,
) -> list:
    """Identify hole patterns: cylindrical features whose centroids lie
    along a common axis.

    For each CylindricalFeature with count >= 2, treat its members'
    centroids as the candidate-pattern points. Test each principal
    axis: if all centroids' projections onto that axis differ
    monotonically AND the off-axis components match within tolerance,
    we have a pattern along that axis.

    Returns a HolePattern per detected pattern.
    """
    patterns: list = []

    for cyl_group in cylinders:
        if cyl_group.count < PATTERN_MIN_HOLES:
            continue
        # Same collapse as the grid detector. .wall and .bore of one
        # stem are not two holes a spacing apart. This group is already
        # one radius and one axis; ``spacing_tol * 10`` is the 0.01 mm
        # placement tolerance.
        unique_faces, centroids = _one_centroid_per_hole(
            list(cyl_group.named_faces), list(cyl_group.centroids),
            spacing_tol * 10)
        if len(centroids) < PATTERN_MIN_HOLES:
            continue

        for axis_name, axis_vec in (('x', (1, 0, 0)),
                                     ('y', (0, 1, 0)),
                                     ('z', (0, 0, 1))):
            # Project each centroid onto the axis.
            projections = [_dot(c, axis_vec) for c in centroids]
            # Off-axis points should all be the same (within tolerance).
            off_axis_axes = [v for v in (
                (1, 0, 0), (0, 1, 0), (0, 0, 1),
            ) if v != axis_vec]
            consistent = True
            for off_v in off_axis_axes:
                off_projs = [_dot(c, off_v) for c in centroids]
                if max(off_projs) - min(off_projs) > spacing_tol * 10:
                    # Off-axis spread too large; this is not a 1D
                    # pattern along this axis.
                    consistent = False
                    break
            if not consistent:
                continue

            # Sort by axis-projection so spacings are positive.
            sorted_pairs = sorted(
                zip(projections, range(len(centroids))),
                key=lambda x: x[0],
            )
            sorted_projs = [p for p, _ in sorted_pairs]
            spacings = tuple(
                sorted_projs[i + 1] - sorted_projs[i]
                for i in range(len(sorted_projs) - 1)
            )

            # Filter out 0-spacing pairs (would mean coincident
            # centroids — shouldn't happen for distinct holes but
            # defensive against degenerate input).
            if any(s < spacing_tol for s in spacings):
                continue

            # Build a sub-feature: since the CylindricalFeature already
            # groups all matching cylinders, the "pattern" really just
            # decorates that group with an axis + spacing tuple. For
            # uniformity with future multi-pattern parts, we still wrap
            # it in HolePattern. When wall and bore were collapsed, the
            # chain has to walk the unique holes or the next spacing is 0.
            if len(unique_faces) == cyl_group.count:
                feature = cyl_group
            else:
                feature = _sub_feature(
                    cyl_group, unique_faces, centroids,
                    list(range(len(unique_faces))),
                )
            patterns.append(HolePattern(
                cylinders=(feature,),
                pattern_axis=axis_name,
                spacings_mm=spacings,
            ))
            break    # First-matching-axis wins; don't double-count

    patterns.extend(_patterns_of_separate_holes(
        cylinders, spacing_tol=spacing_tol, hole_faces=hole_faces))
    return patterns


def _patterns_of_separate_holes(cylinders, *, spacing_tol, hole_faces):
    """Collinear ``part.hole`` bores that each stayed their own feature.

    ``baseline_rule`` reads ``HolePattern.cylinders[0]``, so the
    separate bores are wrapped as one ``CylindricalFeature``. Faces
    outside ``hole_faces`` are left alone. ``None`` keeps the previous
    behaviour: only a ``CylindricalFeature`` with ``count >= 2`` is a
    pattern.
    """
    if not hole_faces:
        return []
    wanted = set(hole_faces)
    singles = []
    for cyl in cylinders:
        if cyl.count != 1:
            continue
        if not (set(cyl.named_faces) & wanted):
            continue
        singles.append(cyl)
    patterns = []
    used = set()
    for index, cyl in enumerate(singles):
        if index in used:
            continue
        family = [cyl]
        used.add(index)
        for other_index, other in enumerate(singles):
            if other_index in used:
                continue
            if abs(other.radius_mm - cyl.radius_mm) > RADIUS_TOLERANCE_MM:
                continue
            if not _axes_parallel(other.axis, cyl.axis, AXIS_PARALLEL_DOT):
                continue
            family.append(other)
            used.add(other_index)
        if len(family) < PATTERN_MIN_HOLES:
            continue
        found = _collinear_pattern(family, spacing_tol)
        if found is not None:
            patterns.append(found)
            continue
        merged = _merged_family(family)
        _, grid_patterns = _identify_hole_grids([merged])
        patterns.extend(grid_patterns)
    return patterns


def _merged_family(family) -> 'CylindricalFeature':
    """One cylinder group for a family of separate bores. Bbox is the union."""
    return CylindricalFeature(
        named_faces=tuple(cyl.named_faces[0] for cyl in family),
        radius_mm=family[0].radius_mm,
        axis=family[0].axis,
        centroids=tuple(cyl.centroids[0] for cyl in family),
        bbox=_combine_bboxes([cyl.bbox for cyl in family]),
    )


def _collinear_pattern(family, spacing_tol):
    centroids = []
    faces = []
    for cyl in family:
        faces.append(cyl.named_faces[0])
        centroids.append(cyl.centroids[0])
    for axis_name, axis_vec in (('x', (1, 0, 0)),
                                 ('y', (0, 1, 0)),
                                 ('z', (0, 0, 1))):
        off_axes = [v for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))
                    if v != axis_vec]
        consistent = True
        for off_v in off_axes:
            off_projs = [_dot(c, off_v) for c in centroids]
            if max(off_projs) - min(off_projs) > spacing_tol * 10:
                consistent = False
                break
        if not consistent:
            continue
        order = sorted(range(len(centroids)),
                       key=lambda i: _dot(centroids[i], axis_vec))
        sorted_centroids = tuple(centroids[i] for i in order)
        sorted_faces = tuple(faces[i] for i in order)
        projections = [_dot(c, axis_vec) for c in sorted_centroids]
        spacings = tuple(
            projections[i + 1] - projections[i]
            for i in range(len(projections) - 1)
        )
        if any(s < spacing_tol for s in spacings):
            continue
        # Projection order, faces paired with centroids. baseline_rule
        # sorts that pair again; alphabetical order would split it.
        merged = CylindricalFeature(
            named_faces=sorted_faces,
            radius_mm=family[0].radius_mm,
            axis=family[0].axis,
            centroids=sorted_centroids,
            bbox=_combine_bboxes([cyl.bbox for cyl in family]),
        )
        return HolePattern(
            cylinders=(merged,),
            pattern_axis=axis_name,
            spacings_mm=spacings,
        )
    return None


# ── Vector math primitives ────────────────────────────────────────────────────

def _normalize(v: tuple) -> tuple:
    """Return v as a unit vector. Returns (0, 0, 0) for the zero vector."""
    mag = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if mag < 1e-12:
        return (0.0, 0.0, 0.0)
    return (v[0] / mag, v[1] / mag, v[2] / mag)


def _dot(a: tuple, b: tuple) -> float:
    """3-vector dot product."""
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _axes_parallel(a: tuple, b: tuple, threshold: float) -> bool:
    """True if axes a and b are parallel or antiparallel within
    threshold (|dot| >= threshold)."""
    return abs(_dot(a, b)) >= threshold


def _combine_bboxes(bboxes: list) -> tuple:
    """Take the union of multiple 3D bboxes. Each is
    ``(x0, y0, z0, x1, y1, z1)``. Skips None entries."""
    valid = [b for b in bboxes if b is not None]
    if not valid:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    x0 = min(b[0] for b in valid)
    y0 = min(b[1] for b in valid)
    z0 = min(b[2] for b in valid)
    x1 = max(b[3] for b in valid)
    y1 = max(b[4] for b in valid)
    z1 = max(b[5] for b in valid)
    return (x0, y0, z0, x1, y1, z1)


def _compound_bbox(compound) -> tuple:
    """Compute the 3D bbox of an OCC compound. Lives here so the
    catalog builder can return a bbox for the whole part. OCC-only;
    raises ImportError if OCC isn't available."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    bnd = Bnd_Box()
    brepbndlib.Add(compound, bnd)
    if bnd.IsVoid():
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return bnd.Get()
