"""
kenforma.drawing.autodim._rules
===============================
Deterministic rules that walk a ``FeatureCatalog`` and emit
``DimensionIntent`` objects — structured representations of "here's
a dimension this part probably wants."

Shipped:
  - D4.2.b — diametral rule (cylindrical features)
  - D4.2.c — linear rule (bounding-box-axis edges)

Coming:
  - D4.2.d — baseline rule (hole-pattern position chains)
  - D4.2.e — ``kenforma autodim`` CLI composing all three rules

Architecture
------------
Each rule is a function::

    def diametral_rule(
        catalog: FeatureCatalog,
        *,
        drawing: 'Drawing',
        drawing_var: str = 'd',
        part_var:    str = 'part',
    ) -> tuple[list[DimensionIntent], list[CatalogNote]]:

It returns:
  - A list of ``DimensionIntent`` for features the rule can dimension
  - A list of ``CatalogNote`` for features the rule sees but can't
    dimension (e.g. unaddressable linear edges per Arc B). The CLI
    surfaces these as "consider adding named faces" hints.

Rules are pure-Python (no OCC) — they consume the catalog, not the
Part. The catalog's OCC introspection is already done by the time
rules run.

DimensionIntent design
----------------------
``suggested_code`` is a literal Python string the user can paste
into their ``.kendraw`` directly. The other fields (kind, priority,
rationale) stay as structured data on the intent. The optional LLM
polish that used to reason over them was removed on 2026-09-26.
The rubric is currently a house-conventions scaffold written by
``--init-rubric`` that no code path consumes.

``priority`` is 1/2/3:
  - 1: "always include" — the dimension is necessary for fabrication
  - 2: "useful" — adds clarity but a careful reader could infer it
  - 3: "optional" — borderline redundant. The optional LLM polish
    that used to prune these was removed on 2026-09-26. The rubric
    is currently a house-conventions scaffold written by
    ``--init-rubric`` that no code path consumes.

Both shipped rules emit priority 1: every cylindrical feature needs
its diameter (hole-bore tooling selection); every bbox-axis dim
defines the overall part envelope (the fabricator needs them).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, Optional

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.autodim._catalog import FeatureCatalog


# ── DimensionIntent ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DimensionIntent:
    """A proposed dimension. The deterministic rules emit these. The
    optional LLM polish that used to prune and adjust them was
    removed on 2026-09-26. The layout pass writes the ``.kendraw``
    Python snippet from the intents the rules emitted. The rubric
    is currently a house-conventions scaffold written by
    ``--init-rubric`` that no code path consumes.

    Fields
    ------
    kind
        One of 'diametral' / 'linear' / 'baseline'. (Angular and
        ordinate not in D4.2's rule set.)
    feature_refs
        Named-face identifiers this dimension anchors to. For a
        diametral dim, length 1 (the representative cylinder face).
        For a linear dim, length 2 (the two parallel bounding faces).
        For a baseline chain, length varies per the pattern.
    view_name
        The variable name of the ``OrthographicView`` in the user's
        ``.kendraw`` that this dimension lives on. The rule picks the
        view whose projection axis is perpendicular to the feature's
        principal axis (so the feature is visible-as-itself rather
        than visible-as-an-edge).
    priority
        1 = always include, 2 = useful, 3 = optional. The optional
        LLM polish that used to prune by priority was removed on
        2026-09-26. The rubric is currently a house-conventions
        scaffold written by ``--init-rubric`` that no code path
        consumes.
    suggested_pos
        Initial ``(x_mm, y_mm)`` placement on the sheet, in
        sheet-mm. The user may adjust it. The optional LLM polish
        that used to move this point was removed on 2026-09-26.
    rationale
        Human-readable one-line note explaining why this dim was
        proposed. Shown in the CLI output. The optional LLM polish
        that used to receive this text was removed on 2026-09-26.
        The rubric is currently a house-conventions scaffold written
        by ``--init-rubric`` that no code path consumes.
    suggested_code
        The literal Python the user can paste into their ``.kendraw``
        to add this dimension. Multi-line.
    """
    kind:           str
    feature_refs:   tuple
    view_name:      str
    priority:       int
    suggested_pos:  tuple
    rationale:      str
    suggested_code: str


@dataclass(frozen=True)
class CatalogNote:
    """A note from a rule about a feature it CAN'T dimension —
    typically because the bounding faces aren't addressable through
    named faces (Arc B catalog output with ``dimensionable=False``).

    The CLI surfaces these as hints like 'this part has a 152.4 mm
    footprint along X but the side faces aren't named — consider
    adding named-face aliases to dimension it.'
    """
    severity: str         # 'info' / 'warning'
    message:  str         # human-readable
    feature_kind: str     # 'linear' / etc — what the rule was looking at


# ── Diametral rule ────────────────────────────────────────────────────────────

#: Default tolerance for auto-generated diametral dimensions. Matches
#: typical machined-hole precision (±0.001 in ≈ ±0.025 mm). User can
#: override per-dim by editing the suggested_code line.
_DIAMETRAL_DEFAULT_TOL_MM: float = 0.025


def diametral_rule(
    catalog: 'FeatureCatalog',
    *,
    drawing: 'Drawing',
    drawing_var: str = 'd',
    part_var:    str = 'part',
    view_var_map: Optional[dict] = None,
    skip_faces=(),
) -> tuple:
    """Emit one DimensionIntent per unique cylindrical feature.

    Parameters
    ----------
    catalog
        The feature catalog from ``build_feature_catalog(part)``.
    drawing
        The user's ``Drawing``. The rule picks views from
        ``drawing.views`` whose projection makes each cylinder visible
        as a circle.
    drawing_var, part_var
        Variable names used in the user's .kendraw — typically ``d``
        and ``part``. Passed into ``suggested_code`` so the snippet
        the user pastes back is syntactically correct against their
        own source.
    view_var_map
        Optional dict mapping ``id(view) -> variable_name`` for the
        views the user defined in their .kendraw. Without this the
        rule falls back to generic names like ``view_0``, ``view_1``,
        which produces snippets the user has to edit. D4.2.e's CLI
        will populate this map by introspecting the .kendraw's
        post-execution namespace.

    Returns
    -------
    (intents, notes)
        ``intents`` is a list of ``DimensionIntent`` — one per
        cylindrical feature in the catalog. ``notes`` is a list of
        ``CatalogNote`` for any cylindrical features the rule
        couldn't place (e.g. no view shows the cylinder as a
        circle).

    What this rule does
    -------------------
    For each ``CylindricalFeature`` in the catalog:

      1. Pick a view whose projection look direction is parallel to
         the cylinder's axis (so the cylinder projects to a circle,
         not a rectangle).
      2. Compute a suggested ``pos`` outside the part's bbox,
         positioned to avoid the diametral leaders bunching up when
         multiple cylinders share a view.
      3. Build a Python snippet using DiametralDimension's constructor.

    Notes
    -----
    For a feature group with count > 1 (e.g. the bracket's 4
    identical holes), only ONE diametral dim is emitted. The
    representative face is the alphabetically-first face ID (from
    ``CylindricalFeature.representative_face``). The rationale
    notes the count: ``"4× ⌀9.525 mm cylindrical feature"``.
    """
    intents: list = []
    notes:   list = []

    if view_var_map is None:
        view_var_map = {}

    # Precompute view info: (var_name, view, look_dir_unit_vec).
    view_records = []
    for v in getattr(drawing, 'views', []):
        var = view_var_map.get(id(v), _fallback_view_var(len(view_records)))
        look_dir = _view_look_direction(v)
        view_records.append((var, v, look_dir))

    if not view_records:
        notes.append(CatalogNote(
            severity='warning',
            message='Drawing has no views; cannot place diametral dims.',
            feature_kind='diametral',
        ))
        return intents, notes

    # Count features per view for placement-offset rotation.
    cylinders_per_view: dict = {}

    skipped = set(skip_faces or ())
    for cyl in catalog.cylinders:
        if skipped and set(cyl.named_faces) & skipped:
            continue
        # Pick the view whose look direction is parallel to the
        # cylinder's axis (so the cylinder appears as a circle).
        match = _pick_view_for_axis(view_records, cyl.axis)
        if match is None:
            notes.append(CatalogNote(
                severity='warning',
                message=(
                    f'No view shows {cyl.representative_face} as a circle '
                    f'(cylinder axis={cyl.axis}). Add a view with '
                    f'look direction parallel to the cylinder axis.'
                ),
                feature_kind='diametral',
            ))
            continue

        view_var, view, look_dir = match
        # Increment per-view count for placement rotation.
        n = cylinders_per_view.get(view_var, 0)
        cylinders_per_view[view_var] = n + 1

        suggested_pos = _compute_diametral_pos(
            catalog_bbox=catalog.bbox,
            view=view,
            slot_index=n,
        )

        diam_mm = 2.0 * cyl.radius_mm
        count_prefix = f'{cyl.count}× ' if cyl.count > 1 else ''
        # Label used both in the rationale and as the snippet's comment.
        # Format: "4× ⌀9.525 mm" for the bracket; "⌀5.000 mm" for a
        # singleton. Including the diameter in the comment is what
        # makes the pasted snippet self-explanatory — without it, a
        # reader of the .kendraw sees "# 4× (auto-dim)" with no clue
        # what's being counted.
        feature_label = f'{count_prefix}⌀{diam_mm:.3f} mm'
        rationale = (
            f'{feature_label} cylindrical feature '
            f'(face: {cyl.representative_face})'
        )

        suggested_code = _diametral_code(
            drawing_var=drawing_var,
            part_var=part_var,
            view_var=view_var,
            face_id=cyl.representative_face,
            pos=suggested_pos,
            tolerance_mm=_DIAMETRAL_DEFAULT_TOL_MM,
            count_comment=feature_label,
            count=cyl.count,
        )

        intents.append(DimensionIntent(
            kind='diametral',
            feature_refs=(cyl.representative_face,),
            view_name=view_var,
            priority=1,
            suggested_pos=suggested_pos,
            rationale=rationale,
            suggested_code=suggested_code,
        ))

    return intents, notes


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fallback_view_var(idx: int) -> str:
    """When the rule doesn't know what the user named their view,
    emit ``view_0``, ``view_1``, etc. The user has to rename these
    in their pasted snippet."""
    return f'view_{idx}'


def _view_look_direction(view) -> tuple:
    """Return the view's look direction as a unit vector in world coords.

    OrthographicView has a ``projection`` string ('top', 'front', etc.)
    that maps to a canonical look direction. The view's actual frame
    matrix is the source of truth, but the projection name suffices
    for the diametral rule's parallel-axis test.
    """
    projection = getattr(view, 'projection', None)
    # Look direction, camera toward the part. The numbers are
    # ``PROJECTION_DIRECTIONS`` so this helper cannot drift from the
    # named-view convention. Parallel tests ignore sign, which is why
    # the 2026-09-07 copy of this table (the negation of the old look
    # on the four horizontal views) still matched after the 180° Z
    # turn: those stored vectors *are* the new looks.
    from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS
    look = PROJECTION_DIRECTIONS.get(projection)
    if look is None or projection == 'iso':
        # 'iso' and other non-orthographic projections don't have a
        # principal-axis look direction; treat as no-match. The diametral
        # rule will skip features that only have iso views available.
        return (0.0, 0.0, 0.0)
    return tuple(float(c) for c in look)


def _pick_view_for_axis(view_records: list, axis: tuple) -> Optional[tuple]:
    """Pick the view whose look direction is parallel (or antiparallel)
    to ``axis``. Returns the matching ``(var_name, view, look_dir)`` or
    ``None`` if no view qualifies.

    Parallel test uses the same threshold as the catalog (0.99999 dot
    product), so a small axis-direction wobble doesn't disqualify a
    view.
    """
    from kenforma.drawing.autodim._catalog import (
        AXIS_PARALLEL_DOT, _axes_parallel,
    )
    for var, view, look_dir in view_records:
        if look_dir == (0.0, 0.0, 0.0):
            continue
        if _axes_parallel(axis, look_dir, AXIS_PARALLEL_DOT):
            return (var, view, look_dir)
    return None


def _compute_diametral_pos(
    *,
    catalog_bbox: tuple,
    view,
    slot_index: int,
) -> tuple:
    """Pick a sheet-mm position for a diametral dim's value text.

    Strategy: place the text outside the part bbox at a 45°/135°/225°/
    315° direction from the view's sheet position. ``slot_index`` rotates
    through the four quadrants so multiple diametral dims on the same
    view don't pile up.

    For the bracket case (4 holes collapsed into 1 feature → 1
    diametral dim), slot 0 places the text up-and-to-the-right of
    the view, which keeps the leader away from any future linear
    dims along the bottom.
    """
    import math
    view_pos = getattr(view, 'pos', (0.0, 0.0))
    # Compute the view's projected bbox span. Use the part bbox's
    # diagonal as a proxy — close enough for a "place text outside
    # the view" heuristic without diving into HLR data.
    x0, y0, _, x1, y1, _ = catalog_bbox
    half_diag = 0.5 * math.hypot(x1 - x0, y1 - y0)
    offset = half_diag * 1.5    # 50% past the bbox extreme

    quadrants = [
        ( 1.0,  1.0),    # upper-right
        (-1.0,  1.0),    # upper-left
        ( 1.0, -1.0),    # lower-right
        (-1.0, -1.0),    # lower-left
    ]
    qx, qy = quadrants[slot_index % 4]
    norm = math.sqrt(2.0)
    return (
        view_pos[0] + qx * offset / norm,
        view_pos[1] + qy * offset / norm,
    )


def _diametral_code(
    *,
    drawing_var:   str,
    part_var:      str,
    view_var:      str,
    face_id:       str,
    pos:           tuple,
    tolerance_mm:  float,
    count_comment: str = '',
    count:         int = 1,
) -> str:
    """Compose the Python snippet for one DiametralDimension.

    When ``count > 1`` the snippet includes ``count=N`` so the rendered
    callout reads ``N× ⌀D.DDD`` per Y14.5 §1.7.5 (one leader pointing
    at a representative hole, count-prefixed text covering all
    identical instances).
    """
    comment = f'# {count_comment} (auto-dim)\n' if count_comment else '# (auto-dim)\n'
    count_line = f'    count={count},\n' if count > 1 else ''
    return (
        comment +
        f'{drawing_var}.annotate(DiametralDimension(\n'
        f'    circle={view_var}.circle({part_var}.named_face({face_id!r})),\n'
        f'    pos=({pos[0]:.3f}, {pos[1]:.3f}),\n'
        f'    tolerance=BilateralTol({tolerance_mm}),\n'
        + count_line +
        '))'
    )


# ── Linear rule ───────────────────────────────────────────────────────────────

#: Default tolerance for auto-generated linear (bbox-axis) dimensions.
#: ±0.13 mm ≈ ±0.005 in — typical machined-edge tolerance for plate/bar
#: stock. Looser than the diametral default because hole positions are
#: more critical than overall part dimensions.
_LINEAR_DEFAULT_TOL_MM: float = 0.13


def linear_rule(
    catalog: 'FeatureCatalog',
    *,
    drawing: 'Drawing',
    drawing_var: str = 'd',
    part_var:    str = 'part',
    view_var_map: Optional[dict] = None,
) -> tuple:
    """Emit one DimensionIntent per dimensionable linear-edge feature
    in the catalog, plus one CatalogNote per unaddressable one.

    Parameters
    ----------
    catalog
        The feature catalog from ``build_feature_catalog(part)``.
    drawing
        The user's ``Drawing``. Linear dims need a view whose look
        direction is PERPENDICULAR to the edge's axis (so the edge
        appears as a line of nonzero length, not a point).
    drawing_var, part_var
        Variable names used in the user's .kendraw — typically ``d``
        and ``part``. See ``diametral_rule`` for the rationale.
    view_var_map
        Optional ``{id(view): variable_name}`` mapping. Without it,
        the rule emits ``view_0``/``view_1`` fallbacks in
        suggested_code that the user must edit.

    Returns
    -------
    (intents, notes)
        ``intents`` contains DimensionIntents for each dimensionable
        edge (both bounding faces are named). ``notes`` contains
        CatalogNotes for each unaddressable edge (geometry visible but
        no named-face anchor) — message format is "this part has a
        152.4 mm X-axis footprint but the side faces aren't named —
        consider adding named-face aliases."

    What this rule does
    -------------------
    For each ``LinearEdgeFeature`` in ``catalog.linear_edges``:

      1. If ``dimensionable=False``: emit an info-level CatalogNote
         describing what's measurable but unaddressable. Skip
         dimension emission.
      2. If ``dimensionable=True``: pick a view whose look direction
         is perpendicular to the edge's measurement axis (so the
         edge appears as a line). For an X-axis edge, this is the
         top or front view (or back/bottom); for Y-axis, top or
         right; for Z-axis, front or right (or any side view).
      3. Build a suggested ``pos`` outside the part bbox along the
         axis perpendicular to both the edge-axis and the view's
         look direction — i.e. the "natural" place to put the
         dimension's value text on that view.
      4. Emit a DimensionIntent at priority 1 with a ``LinearDimension``
         suggested_code snippet.

    Notes
    -----
    Unlike the diametral rule, multiple views can host a linear dim
    for the same edge (e.g. a Z-axis dim could go on the front view
    or any side view). The rule picks the FIRST view in
    ``drawing.views`` that qualifies. The optional LLM polish that
    used to move dimensions between views was removed on 2026-09-26.
    The rubric is currently a house-conventions scaffold written by
    ``--init-rubric`` that no code path consumes.
    """
    intents: list = []
    notes:   list = []

    if view_var_map is None:
        view_var_map = {}

    view_records = []
    for v in getattr(drawing, 'views', []):
        var = view_var_map.get(id(v), _fallback_view_var(len(view_records)))
        look_dir = _view_look_direction(v)
        view_records.append((var, v, look_dir))

    for edge in catalog.linear_edges:
        # ── Unaddressable: emit a note, skip dimension ───────────────────
        if not edge.dimensionable:
            notes.append(CatalogNote(
                severity='info',
                message=(
                    f'Part has a {edge.distance_mm:.3f} mm '
                    f'{edge.axis.upper()}-axis footprint but the bounding '
                    f'faces aren\'t addressable through named faces — '
                    f'consider adding named-face aliases (e.g. '
                    f'Boss1.side_0) to dimension this edge.'
                ),
                feature_kind='linear',
            ))
            continue

        # ── Pick a view perpendicular to the edge's axis ─────────────────
        edge_axis_vec = _axis_name_to_vec(edge.axis)
        match = _pick_view_perpendicular_to_axis(view_records, edge_axis_vec)
        if match is None:
            notes.append(CatalogNote(
                severity='warning',
                message=(
                    f'No view shows the {edge.axis.upper()}-axis edge '
                    f'(faces={edge.named_faces}) at nonzero length. '
                    f'Add a view perpendicular to this axis.'
                ),
                feature_kind='linear',
            ))
            continue

        view_var, view, look_dir = match
        suggested_pos = _compute_linear_pos(
            catalog_bbox=catalog.bbox,
            view=view,
            edge_axis=edge.axis,
            view_look_dir=look_dir,
        )

        rationale = (
            f'{edge.axis.upper()}-axis bbox dimension '
            f'({edge.distance_mm:.3f} mm) between '
            f'{edge.named_faces[0]} and {edge.named_faces[1]}'
        )

        # Anchor on a bounding edge of each face rather than the face
        # centroid: the view that shows this span sees both bounding
        # faces edge-on, where a centroid anchor does not resolve and
        # the dimension is silently dropped at render time.
        edge_indices = _span_edge_indices(
            part=getattr(view, 'part', None),
            face_a=edge.named_faces[0],
            face_b=edge.named_faces[1],
            axis=edge.axis,
            catalog_bbox=catalog.bbox,
        )
        edge_from, edge_to = edge_indices if edge_indices else (None, None)

        suggested_code = _linear_code(
            drawing_var=drawing_var,
            part_var=part_var,
            view_var=view_var,
            face_from=edge.named_faces[0],
            face_to=edge.named_faces[1],
            pos=suggested_pos,
            tolerance_mm=_LINEAR_DEFAULT_TOL_MM,
            axis=edge.axis,
            distance_mm=edge.distance_mm,
            edge_from=edge_from,
            edge_to=edge_to,
        )

        intents.append(DimensionIntent(
            kind='linear',
            feature_refs=edge.named_faces,
            view_name=view_var,
            priority=1,
            suggested_pos=suggested_pos,
            rationale=rationale,
            suggested_code=suggested_code,
        ))

    return intents, notes


# ── Linear-rule helpers ───────────────────────────────────────────────────────

def _axis_name_to_vec(axis: str) -> tuple:
    """Map ``'x'`` / ``'y'`` / ``'z'`` to a unit vector. Unknown
    axis names return the zero vector."""
    return {
        'x': (1.0, 0.0, 0.0),
        'y': (0.0, 1.0, 0.0),
        'z': (0.0, 0.0, 1.0),
    }.get(axis, (0.0, 0.0, 0.0))


#: Component index of each principal axis, for off-axis arithmetic.
_AXIS_INDEX: dict = {'x': 0, 'y': 1, 'z': 2}


def _span_edge_indices(
    part, face_a: str, face_b: str, axis: str, catalog_bbox: tuple,
) -> Optional[tuple]:
    """Pick one bounding edge on each face so a span dimension renders.

    Why an edge and not the face centroid
    -------------------------------------
    A bbox span's two bounding faces have normals along the span axis,
    and the view a span rule picks looks *perpendicular* to that axis —
    so in that view both faces are seen edge-on. They project to a line
    with no area, contribute no entry to the view's face-to-polyline
    map, and ``view.endpoint(face, at='centroid')`` raises
    ``UnboundFaceError``. ``Drawing.export`` catches that and skips the
    annotation, so the dimension silently never reaches the drawing.
    Worse, a side face pointing away from the camera is not resolvable
    in *any* orthographic view.

    A ``NamedEdge`` resolves geometrically — straight from the OCC
    edge's 3D point through the view's projector, with no HLR
    visibility lookup (see ``OrthographicView._resolve_edge_point``).
    So an edge anchor works for an edge-on face and for a back-facing
    one alike, which is what makes the span renderable.

    Returns ``(index_a, index_b)`` into each face's ``.edges`` list, or
    None when either face exposes no usable edges — in which case the
    caller falls back to the centroid anchor and the pre-existing
    behaviour.

    Which edge, in order
    --------------------
    1. **Minimise the off-axis separation** between the two midpoints.
       ``LinearDimension`` measures straight-line distance, so a pair
       that differs only along the span axis measures the span itself
       rather than a diagonal across it.
    2. **Prefer the outline.** Among those, take the pair sitting
       furthest from the part's centre in the off-axis plane — the
       silhouette of the part rather than a line through the middle of
       it, which is where a drafter starts an extension line.
    3. **Break ties on edge index**, so the choice is stable across
       runs and across part edits that don't change the edge set.
    """
    import math

    axis_i = _AXIS_INDEX.get(axis)
    if axis_i is None:
        return None
    try:
        edges_a = part.named_face(face_a).edges
        edges_b = part.named_face(face_b).edges
    except Exception:
        return None
    if not edges_a or not edges_b:
        return None

    off = [i for i in (0, 1, 2) if i != axis_i]
    x0, y0, z0, x1, y1, z1 = catalog_bbox
    centre = (0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1))

    best_key = None
    best_pair = None
    for ia, ea in enumerate(edges_a):
        try:
            ma = ea.midpoint
        except Exception:
            continue
        for ib, eb in enumerate(edges_b):
            try:
                mb = eb.midpoint
            except Exception:
                continue
            separation = math.hypot(*[ma[k] - mb[k] for k in off])
            from_centre = math.hypot(
                *[0.5 * (ma[k] + mb[k]) - centre[k] for k in off])
            key = (round(separation, 6), -round(from_centre, 6), ia, ib)
            if best_key is None or key < best_key:
                best_key, best_pair = key, (ia, ib)
    return best_pair


def _centroid_of(cyl, face_id: str) -> tuple:
    """The 3D centroid a CylindricalFeature records for one hole."""
    for fid, centroid in zip(cyl.named_faces, cyl.centroids):
        if fid == face_id:
            return centroid
    return cyl.centroids[0]


def _datum_edge_index(part, face_id: str, axis: str,
                      target: tuple) -> Optional[int]:
    """Pick the edge on a datum face to measure a feature from.

    Same reasoning as ``_span_edge_indices``: the datum face is a side
    face seen edge-on in the view that shows the pattern, so only an
    edge anchor resolves. A ``BaselineDimension`` measures along one
    axis, so every edge of the face gives the same value; the choice
    is purely about where the extension line starts. Take the edge
    whose midpoint is nearest the measured feature in the off-axis
    plane — the shortest, least crossing extension line — and break
    ties on index for stability.
    """
    import math

    axis_i = _AXIS_INDEX.get(axis)
    if axis_i is None:
        return None
    try:
        edges = part.named_face(face_id).edges
    except Exception:
        return None
    if not edges:
        return None
    off = [i for i in (0, 1, 2) if i != axis_i]
    best_key = None
    best_index = None
    for i, e in enumerate(edges):
        try:
            m = e.midpoint
        except Exception:
            continue
        key = (round(math.hypot(*[m[k] - target[k] for k in off]), 6), i)
        if best_key is None or key < best_key:
            best_key, best_index = key, i
    return best_index


def _anchor_expr(part_var: str, face_id: str,
                 edge_index: Optional[int]) -> str:
    """Render the Python for one dimension anchor.

    ``None`` gives the face-centroid anchor the rules have always
    emitted; an index gives the midpoint of that face's Nth bounding
    edge, which resolves even where the face itself does not.
    """
    if edge_index is None:
        return f'{part_var}.named_face({face_id!r})'
    return f'{part_var}.named_face({face_id!r}).edges[{edge_index}]'


def _pick_view_perpendicular_to_axis(
    view_records: list, axis: tuple,
) -> Optional[tuple]:
    """Pick the first view whose look direction is PERPENDICULAR to
    ``axis`` (dot product ≈ 0). Returns the matching
    ``(var_name, view, look_dir)`` or ``None``.

    "Perpendicular" means the edge along ``axis`` appears as a line
    of nonzero length on the view, not as a point. For an X-axis
    edge, the perpendicular views are those looking along Y or Z
    (top, bottom, front, back).
    """
    from kenforma.drawing.autodim._catalog import _dot

    for var, view, look_dir in view_records:
        if look_dir == (0.0, 0.0, 0.0):
            continue
        # Perpendicular: dot product within tolerance of zero. Use
        # the catalog's parallel threshold complement (1 - 0.99999 =
        # 1e-5) as the "small enough to be perpendicular" bar.
        if abs(_dot(axis, look_dir)) < 1e-5:
            return (var, view, look_dir)
    return None


def _compute_linear_pos(
    *,
    catalog_bbox: tuple,
    view,
    edge_axis: str,
    view_look_dir: tuple,
) -> tuple:
    """Pick a sheet-mm position for a linear dim's value text.

    Strategy: the dim's value text sits *outside* the projected view
    along the axis that's perpendicular to BOTH the edge axis and
    the view's look direction. For an X-axis edge shown on the top
    view (look_dir=Z), the perpendicular is Y; the text sits below
    the projected view at a fixed offset.

    For D4.2.c this is a simple offset heuristic — 20 mm below or to
    the right of the view's sheet position. D4.2.e's layout pass can
    refine with stacking-level awareness when multiple linear dims
    share a view.
    """
    import math
    view_pos = getattr(view, 'pos', (0.0, 0.0))
    x0, y0, _, x1, y1, _ = catalog_bbox

    if edge_axis == 'x':
        # X-axis dim: text sits BELOW the view (Y- direction on sheet).
        offset = 20.0   # mm below view's sheet center
        return (view_pos[0], view_pos[1] - 0.5 * (y1 - y0) - offset)
    if edge_axis == 'y':
        # Y-axis dim: text sits to the RIGHT of the view (X+ direction).
        offset = 20.0
        return (view_pos[0] + 0.5 * (x1 - x0) + offset, view_pos[1])
    # Z-axis dim (or unknown): text sits to the LEFT of the view.
    offset = 20.0
    if edge_axis == 'z':
        return (view_pos[0] - 0.5 * (x1 - x0) - offset, view_pos[1])
    return (view_pos[0], view_pos[1])


def _linear_code(
    *,
    drawing_var:   str,
    part_var:      str,
    view_var:      str,
    face_from:     str,
    face_to:       str,
    pos:           tuple,
    tolerance_mm:  float,
    axis:          str,
    distance_mm:   float,
    edge_from:     Optional[int] = None,
    edge_to:       Optional[int] = None,
) -> str:
    """Compose the Python snippet for one LinearDimension.

    The from_ and to_ ViewPoints anchor to the two parallel bounding
    faces. With ``edge_from`` / ``edge_to`` they anchor on the midpoint
    of that face's Nth bounding edge; without them they fall back to
    the face centroid. For an axis-aligned bbox dim either anchoring
    gives exactly the bbox-axis distance, but only the edge anchor
    resolves when the bounding faces are seen edge-on in this view —
    see ``_span_edge_indices``.
    """
    comment = f'# {axis.upper()}-axis dim ({distance_mm:.3f} mm) (auto-dim)\n'
    at_from = 'midpoint' if edge_from is not None else 'centroid'
    at_to   = 'midpoint' if edge_to   is not None else 'centroid'
    return (
        comment +
        f'{drawing_var}.annotate(LinearDimension(\n'
        f'    from_={view_var}.endpoint({_anchor_expr(part_var, face_from, edge_from)}, at={at_from!r}),\n'
        f'    to_  ={view_var}.endpoint({_anchor_expr(part_var, face_to, edge_to)},   at={at_to!r}),\n'
        f'    pos=({pos[0]:.3f}, {pos[1]:.3f}),\n'
        f'    tolerance=BilateralTol({tolerance_mm}),\n'
        f'))'
    )


# ── Baseline rule ─────────────────────────────────────────────────────────────

#: Default tolerance for auto-generated baseline (hole-pattern) dims.
#: ±0.025 mm matches the diametral default — hole positions are
#: fabrication-critical and need tight tolerances. Y14.5 §1.8.15
#: baseline dims commonly use this class of tolerance.
_BASELINE_DEFAULT_TOL_MM: float = 0.025


def baseline_rule(
    catalog: 'FeatureCatalog',
    *,
    drawing: 'Drawing',
    drawing_var: str = 'd',
    part_var:    str = 'part',
    view_var_map: Optional[dict] = None,
) -> tuple:
    """Emit BaselineDimension DimensionIntents for hole patterns.

    For each ``HolePattern`` in ``catalog.hole_patterns`` that has at
    least 2 holes, emit a baseline chain: each non-origin hole gets
    a DimensionIntent measuring its distance back to the first hole
    (the origin), with increasing ``level`` values to stack the
    dimension lines without collision.

    Parameters
    ----------
    catalog
        The feature catalog. ``catalog.hole_patterns`` is the input.
    drawing
        The user's ``Drawing``. Baseline dims need a view
        perpendicular to the pattern axis (so the holes appear as a
        row across the view).
    drawing_var, part_var
        Variable names from the user's .kendraw.
    view_var_map
        ``{id(view): variable_name}`` for view name resolution.

    Returns
    -------
    (intents, notes)

    What this rule does
    -------------------
    For each ``HolePattern``:
      1. Pick a view perpendicular to the pattern axis. Without one,
         emit a CatalogNote and skip the pattern.
      2. Sort the pattern's underlying cylinder face IDs by position
         along the pattern axis (the HolePattern already stores
         spacings in ascending order, but we re-derive the per-hole
         positions here from each CylindricalFeature's centroids
         since the pattern itself is just a wrapper).
      3. The first hole (lowest projection along axis) is the origin.
         Each subsequent hole gets a BaselineDimension with
         ``level=N-1`` (where N is the hole's 1-indexed position).
      4. Emit one DimensionIntent per non-origin hole, at priority 1.

    Notes
    -----
    A 4-hole pattern emits 3 intents (hole_1, hole_2, hole_3 vs
    hole_0 as origin). The CLI's output will show all three; the
    user pastes the ones they want.

    Each pattern's HolePattern wraps a single CylindricalFeature
    whose named_faces tuple contains all the hole IDs in alphabetical
    order. The rule re-sorts by axis projection for the baseline
    chain (alphabetical order ≠ geometric order in general).
    """
    intents: list = []
    notes:   list = []

    if view_var_map is None:
        view_var_map = {}

    view_records = []
    for v in getattr(drawing, 'views', []):
        var = view_var_map.get(id(v), _fallback_view_var(len(view_records)))
        look_dir = _view_look_direction(v)
        view_records.append((var, v, look_dir))

    for pattern in catalog.hole_patterns:
        # Need at least 2 holes for a baseline.
        if pattern.count < 2:
            continue

        # ── Pick view perpendicular to pattern axis ─────────────────────
        axis_vec = _axis_name_to_vec(pattern.pattern_axis)
        match = _pick_view_perpendicular_to_axis(view_records, axis_vec)
        if match is None:
            notes.append(CatalogNote(
                severity='warning',
                message=(
                    f'No view shows the {pattern.pattern_axis.upper()}-axis '
                    f'hole pattern (faces={pattern.cylinders[0].named_faces}) '
                    f'at full length. Add a view perpendicular to this axis.'
                ),
                feature_kind='baseline',
            ))
            continue
        view_var, view, _ = match

        # ── Sort hole faces by position along the pattern axis ──────────
        # HolePattern's cylinders[0] is the single CylindricalFeature
        # holding all the hole IDs and their centroids. We need to pair
        # each face_id with its centroid and sort by axis projection.
        cyl = pattern.cylinders[0]
        from kenforma.drawing.autodim._catalog import _dot
        face_with_proj = [
            (face_id, _dot(centroid, axis_vec))
            for face_id, centroid in zip(cyl.named_faces, cyl.centroids)
        ]
        face_with_proj.sort(key=lambda x: x[1])
        sorted_face_ids = [pair[0] for pair in face_with_proj]

        # ── First face is the origin, rest are baseline-dim features ────
        origin_face = sorted_face_ids[0]

        for i, feature_face in enumerate(sorted_face_ids[1:], start=1):
            level = i - 1  # 0 for first non-origin hole, 1 for next, etc.
            # Cumulative distance from origin = sum of first i spacings.
            distance = sum(pattern.spacings_mm[:i])
            suggested_pos = _compute_baseline_pos(
                catalog_bbox=catalog.bbox,
                view=view,
                pattern_axis=pattern.pattern_axis,
                level=level,
            )

            rationale = (
                f'{pattern.pattern_axis.upper()}-axis hole-pattern position '
                f'(hole {i+1} of {pattern.count}, '
                f'{distance:.3f} mm from origin {origin_face})'
            )

            suggested_code = _baseline_code(
                drawing_var=drawing_var,
                part_var=part_var,
                view_var=view_var,
                origin_face=origin_face,
                feature_face=feature_face,
                axis=pattern.pattern_axis,
                level=level,
                tolerance_mm=_BASELINE_DEFAULT_TOL_MM,
                distance_mm=distance,
            )

            intents.append(DimensionIntent(
                kind='baseline',
                feature_refs=(origin_face, feature_face),
                view_name=view_var,
                priority=1,
                suggested_pos=suggested_pos,
                rationale=rationale,
                suggested_code=suggested_code,
            ))

    return intents, notes


# ── Baseline-rule helpers ─────────────────────────────────────────────────────

def _compute_baseline_pos(
    *,
    catalog_bbox: tuple,
    view,
    pattern_axis: str,
    level: int,
) -> tuple:
    """Pick a sheet-mm position for the baseline chain's first dimension's
    value text. Subsequent levels stack at ``BASELINE_LEVEL_STEP_MM``
    additional offset, which the BaselineDimension constructor handles
    via the ``level`` parameter — so this returns the position for the
    bottom-of-stack value text only.

    Strategy: place stack ON THE OPPOSITE side of the view from the
    LinearDimension's bbox-axis dim. For an X-axis pattern shown on
    the top view, the linear X-bbox-dim goes BELOW the view; the
    baseline chain goes ABOVE the view. This separates the two
    dimension families visually.
    """
    import math
    view_pos = getattr(view, 'pos', (0.0, 0.0))
    x0, y0, _, x1, y1, _ = catalog_bbox

    # Top-of-view offset for X-axis pattern; right-of-view for Y-axis
    # pattern; top-of-view for Z-axis (rare for hole patterns).
    base_offset = 15.0    # mm above/right of bbox edge
    if pattern_axis == 'x':
        return (view_pos[0], view_pos[1] + 0.5 * (y1 - y0) + base_offset)
    if pattern_axis == 'y':
        return (view_pos[0] + 0.5 * (x1 - x0) + base_offset, view_pos[1])
    return (view_pos[0], view_pos[1] + 0.5 * (y1 - y0) + base_offset)


def _baseline_code(
    *,
    drawing_var:   str,
    part_var:      str,
    view_var:      str,
    origin_face:   str,
    feature_face:  str,
    axis:          str,
    level:         int,
    tolerance_mm:  float,
    distance_mm:   float,
) -> str:
    """Compose the Python snippet for one BaselineDimension."""
    comment = (
        f'# {axis.upper()}-axis hole position '
        f'({distance_mm:.3f} mm from origin) (auto-dim)\n'
    )
    return (
        comment +
        f'{drawing_var}.annotate(BaselineDimension(\n'
        f'    origin ={view_var}.endpoint({part_var}.named_face({origin_face!r}),  at=\'centroid\'),\n'
        f'    feature={view_var}.endpoint({part_var}.named_face({feature_face!r}), at=\'centroid\'),\n'
        f'    axis={axis!r},\n'
        f'    level={level},\n'
        f'    tolerance=BilateralTol({tolerance_mm}),\n'
        f'))'
    )


# ── Pattern-position rule ─────────────────────────────────────────────────────

#: Default tolerance for auto-generated edge-to-hole position dims.
#: ±0.13 mm matches the linear-bbox default; the holes' absolute
#: position on the plate is a fabrication tolerance, not a hole-
#: precision tolerance.
_PATTERN_POSITION_DEFAULT_TOL_MM: float = 0.13


def pattern_position_rule(
    catalog: 'FeatureCatalog',
    *,
    drawing: 'Drawing',
    drawing_var: str = 'd',
    part_var:    str = 'part',
    view_var_map: Optional[dict] = None,
) -> tuple:
    """Emit edge-to-hole-pattern position dimensions.

    For each ``HolePattern`` in the catalog, emit:
      - ONE linear dim from the plate edge perpendicular to the
        pattern axis to the first (lowest-projection) hole. Specifies
        where the pattern starts along its axis.
      - ONE linear dim from the plate edge perpendicular to the
        pattern's off-axis direction to any hole (all share the same
        off-axis position in a 1D pattern). Specifies where the hole
        row sits perpendicular to the pattern.

    Together these fully constrain the hole pattern's position on
    the part — combined with the pattern-span dim from the baseline
    rule, a machinist can locate every hole. Without these, the
    spacing dims constrain hole-to-hole but leave the pattern free
    to translate anywhere on the plate.

    Requires named side faces (the Boss1.side_N matchability that
    came in with resolve_extrude_side_plane). If the catalog's
    linear_edges report dimensionable=False for the relevant axes,
    the rule emits CatalogNotes pointing at the missing named
    faces.

    Parameters / returns: same shape as the other autodim rules.

    Notes
    -----
    The rule emits the MINIMUM number of dimensions per Y14.5's
    "no redundant dimensions" convention, and a 2D hole grid is the
    case where that takes an explicit skip rather than falling out.
    A grid reaches the catalog as **two** patterns — a row and a
    column through one shared corner hole — and the pair of dims this
    rule emits for the row already locates that hole on both axes.
    Emitting them again for the column would be the same two
    dimensions twice over: the redundancy the convention forbids, and
    a contradiction on the sheet the moment one of the two is edited.
    So the column half is skipped here. Its *spacings* are not
    skipped: ``baseline_rule`` runs over both halves, which is what
    dimensions the grid in the second direction.
    """
    intents: list = []
    notes:   list = []

    if view_var_map is None:
        view_var_map = {}

    view_records = []
    for v in getattr(drawing, 'views', []):
        var = view_var_map.get(id(v), _fallback_view_var(len(view_records)))
        look_dir = _view_look_direction(v)
        view_records.append((var, v, look_dir))

    # Build a lookup: edge_axis → LinearEdgeFeature, for quick access
    # to the side faces. We need both axes for any pattern (along-axis
    # edge for the "first-hole" dim, off-axis edge for the "hole-row"
    # dim).
    edges_by_axis: dict = {}
    for edge in catalog.linear_edges:
        edges_by_axis[edge.axis] = edge

    for pattern in catalog.hole_patterns:
        if pattern.count < 2:
            continue
        if pattern.grid_role == 'column':
            # The row half of this grid located their shared origin
            # hole on both axes already. See the Notes above.
            continue
        cyl = pattern.cylinders[0]
        pattern_axis = pattern.pattern_axis    # 'x', 'y', or 'z'

        # ── Find first hole (smallest projection along pattern axis) ────
        axis_vec = _axis_name_to_vec(pattern_axis)
        from kenforma.drawing.autodim._catalog import _dot
        face_with_proj = [
            (face_id, _dot(centroid, axis_vec))
            for face_id, centroid in zip(cyl.named_faces, cyl.centroids)
        ]
        face_with_proj.sort(key=lambda x: x[1])
        first_hole_face = face_with_proj[0][0]

        # ── Pick a view perpendicular to the pattern axis ───────────────
        # This is the view both dims will live on (the hole pattern's
        # natural view).
        match = _pick_view_perpendicular_to_axis(view_records, axis_vec)
        if match is None:
            notes.append(CatalogNote(
                severity='warning',
                message=(
                    f'No view shows the hole-pattern axis '
                    f'({pattern_axis.upper()}) at full length. '
                    f'Add a view perpendicular to this axis to '
                    f'auto-dim hole positions.'
                ),
                feature_kind='pattern_position',
            ))
            continue
        view_var, view, look_dir = match

        # ── Along-axis edge (e.g. X-min edge for X-axis pattern) ────────
        along_edge = edges_by_axis.get(pattern_axis)
        if along_edge is None or not along_edge.dimensionable:
            notes.append(CatalogNote(
                severity='info',
                message=(
                    f'Hole-pattern position along {pattern_axis.upper()} '
                    f'axis can\'t be dimensioned — the bounding side '
                    f'faces aren\'t addressable. Add named-face aliases '
                    f'(e.g. Boss1.side_0) or check the part\'s sketch.'
                ),
                feature_kind='pattern_position',
            ))
        else:
            # along_edge.named_faces is (low_geometric, high_geometric)
            # by convention (see LinearEdgeFeature docstring). The first
            # hole has the smallest projection, so the low-geometric
            # side is the one nearest to it — exactly the datum we want.
            edge_face = along_edge.named_faces[0]
            distance = abs(face_with_proj[0][1])    # first hole's projection
            rationale = (
                f'{pattern_axis.upper()}-axis hole-pattern origin '
                f'(distance from {edge_face} to first hole '
                f'{first_hole_face})'
            )
            suggested_pos = _compute_pattern_position_pos(
                catalog_bbox=catalog.bbox, view=view,
                pattern_axis=pattern_axis, role='along',
            )
            first_hole_centroid = _centroid_of(cyl, first_hole_face)
            suggested_code = _pattern_position_code(
                drawing_var=drawing_var, part_var=part_var,
                view_var=view_var,
                datum_face=edge_face,
                datum_edge=_datum_edge_index(
                    getattr(view, 'part', None), edge_face,
                    pattern_axis, first_hole_centroid),
                feature_face=first_hole_face,
                axis=pattern_axis,
                tolerance_mm=_PATTERN_POSITION_DEFAULT_TOL_MM,
                distance_mm=distance,
            )
            intents.append(DimensionIntent(
                kind='baseline',
                feature_refs=(edge_face, first_hole_face),
                view_name=view_var,
                priority=1,
                suggested_pos=suggested_pos,
                rationale=rationale,
                suggested_code=suggested_code,
            ))

        # ── Off-axis edge (Y-min for X-axis pattern) ────────────────────
        # The off-axis direction is the OTHER in-view axis. View-look-dir
        # is the third axis; the two in-view axes are the remaining
        # principal axes. For an X-axis pattern with a top view
        # (look_dir = Z), the in-view axes are X and Y; X is the
        # pattern axis, so Y is the off-axis direction.
        off_axes = []
        for cand_axis in ('x', 'y', 'z'):
            if cand_axis == pattern_axis:
                continue
            cand_vec = _axis_name_to_vec(cand_axis)
            # Skip the view's look-dir axis.
            if abs(_dot(cand_vec, look_dir)) > 0.99:
                continue
            off_axes.append(cand_axis)
        if not off_axes:
            # Shouldn't happen on a sane orthographic view, but guard.
            continue
        off_axis = off_axes[0]

        off_edge = edges_by_axis.get(off_axis)
        if off_edge is None or not off_edge.dimensionable:
            notes.append(CatalogNote(
                severity='info',
                message=(
                    f'Hole-pattern row position along {off_axis.upper()} '
                    f'axis can\'t be dimensioned — the bounding side '
                    f'faces aren\'t addressable.'
                ),
                feature_kind='pattern_position',
            ))
            continue

        # The off-axis position is the centroid's coord along off_axis
        # (same for all holes in a 1D pattern, by definition).
        off_vec = _axis_name_to_vec(off_axis)
        any_hole_centroid = cyl.centroids[0]
        off_proj = _dot(any_hole_centroid, off_vec)
        # named_faces[0] is the geometric-low side (smallest projection
        # along off_axis). For typical parts the hole row sits closer
        # to one edge than the other; we anchor to the geometric-low
        # side and the dim value is abs(hole_off_proj - low_proj).
        # If the hole row is closer to the HIGH side, the dim still
        # renders correctly — just measures the longer distance.
        # A future refinement could compare distances and pick the
        # smaller one as the datum.
        edge_face = off_edge.named_faces[0]
        # Pair with the first hole again (any hole would do; first is
        # canonical for stability).
        rationale = (
            f'{off_axis.upper()}-axis hole-pattern row position '
            f'(distance from {edge_face} to hole row '
            f'at {first_hole_face})'
        )
        suggested_pos = _compute_pattern_position_pos(
            catalog_bbox=catalog.bbox, view=view,
            pattern_axis=pattern_axis, role='off',
        )
        suggested_code = _pattern_position_code(
            drawing_var=drawing_var, part_var=part_var,
            view_var=view_var,
            datum_face=edge_face,
            datum_edge=_datum_edge_index(
                getattr(view, 'part', None), edge_face,
                off_axis, any_hole_centroid),
            feature_face=first_hole_face,
            axis=off_axis,
            tolerance_mm=_PATTERN_POSITION_DEFAULT_TOL_MM,
            distance_mm=abs(off_proj),
        )
        intents.append(DimensionIntent(
            kind='baseline',
            feature_refs=(edge_face, first_hole_face),
            view_name=view_var,
            priority=1,
            suggested_pos=suggested_pos,
            rationale=rationale,
            suggested_code=suggested_code,
        ))

    return intents, notes


def _pattern_position_code(
    *,
    drawing_var:   str,
    part_var:      str,
    view_var:      str,
    datum_face:    str,
    datum_edge:    Optional[int],
    feature_face:  str,
    axis:          str,
    tolerance_mm:  float,
    distance_mm:   float,
) -> str:
    """Compose the Python snippet for one edge-to-feature position dim.

    Emitted as a ``BaselineDimension`` rather than a
    ``LinearDimension``. A position dimension has to measure *along*
    the axis — "the first hole sits 19.05 mm in from this edge" —
    but ``LinearDimension`` measures straight-line distance between
    its two anchors (its docstring calls axis-aligned measurement
    later work). The datum edge and the hole centre differ on two
    axes, and no edge of the datum face shares the hole's off-axis
    position, so a LinearDimension between them can only ever render
    the diagonal: 26.941 mm on the bracket, not the 19.050 mm the
    dimension means. ``BaselineDimension`` takes an ``axis`` and
    measures along it, which is also how Y14.5 §1.8.15 locates a
    feature from a datum.
    """
    comment = (
        f'# {axis.upper()}-axis position '
        f'({distance_mm:.3f} mm from {datum_face}) (auto-dim)\n'
    )
    at_datum = 'midpoint' if datum_edge is not None else 'centroid'
    return (
        comment +
        f'{drawing_var}.annotate(BaselineDimension(\n'
        f'    origin ={view_var}.endpoint({_anchor_expr(part_var, datum_face, datum_edge)}, at={at_datum!r}),\n'
        f'    feature={view_var}.endpoint({part_var}.named_face({feature_face!r}), at=\'centroid\'),\n'
        f'    axis={axis!r},\n'
        f'    tolerance=BilateralTol({tolerance_mm}),\n'
        f'))'
    )


def _compute_pattern_position_pos(
    *,
    catalog_bbox: tuple,
    view,
    pattern_axis: str,
    role: str,
) -> tuple:
    """Pick a sheet-mm position for a pattern-position dim's value text.

    The two dims for a single pattern shouldn't overlap each other or
    the existing linear-bbox / baseline-chain dims. Heuristic:
      - 'along' (pattern-axis dim): offset below the view, but DIFFERENT
        from the linear-rule's X-dim position so they don't stack.
      - 'off' (off-axis dim): offset to the side of the view, but
        OPPOSITE from the linear-rule's Y-dim position.

    Refining placement to actually avoid collisions is a layout-pass
    concern (D4.2.e clamping happens after this).
    """
    import math
    view_pos = getattr(view, 'pos', (0.0, 0.0))
    x0, y0, _, x1, y1, _ = catalog_bbox

    if role == 'along':
        # Pattern axis: place below view, shifted left/right per axis.
        if pattern_axis == 'x':
            return (view_pos[0] - 0.25 * (x1 - x0),
                    view_pos[1] - 0.5 * (y1 - y0) - 30.0)
        if pattern_axis == 'y':
            return (view_pos[0] + 0.5 * (x1 - x0) + 30.0,
                    view_pos[1] - 0.25 * (y1 - y0))
        return (view_pos[0], view_pos[1] - 30.0)
    # role == 'off'
    if pattern_axis == 'x':
        # Off-axis is Y; place to the LEFT (opposite of linear-Y default
        # which is right-of-view).
        return (view_pos[0] - 0.5 * (x1 - x0) - 20.0, view_pos[1])
    if pattern_axis == 'y':
        # Off-axis is X; place ABOVE (opposite of linear-X default
        # which is below).
        return (view_pos[0], view_pos[1] + 0.5 * (y1 - y0) + 20.0)
    return (view_pos[0], view_pos[1] + 20.0)
