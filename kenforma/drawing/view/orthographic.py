"""
kenforma.drawing.view.orthographic
==================================
``OrthographicView`` — a top / front / right / left / bottom / back / iso
projection of a Part onto the drawing sheet.

The HLR computation runs lazily on first access: ``view.endpoint(...)``
or render-time consumption triggers the OCC pipeline. This keeps the
``.kendraw`` author's call site fast — constructing a view is cheap,
projection happens when something actually needs the geometry.

See ``docs/phase-d2-drawings-design.md`` §View ABC and the
``OrthographicView`` data model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import View
from kenforma.drawing.view._hidden_line import (
    HiddenLineData,
    HLRError,
    HLRUnavailableError,
    alongside_bound_value,
    hole_bore_role,
    project_part,
    _occ_available,
    _project_point,
)

if TYPE_CHECKING:
    from kenforma.part import Part
    from kenforma.geometry.face import NamedFace


# ── Projection direction map ──────────────────────────────────────────────────

#: Standard view name → unit vector camera direction. The vector points
#: from the viewer toward the part along its line of sight; HLR projects
#: onto the plane perpendicular to this.
#:
#: Convention — Andrew's ruling of 2026-09-27, stated in
#: ``docs/drawings-view-convention.md``. **Z up, front on −Y**, the
#: FreeCAD / NX / Fusion convention. It is the 2026-09-07 map rotated
#: 180° about world Z: every look, screen-right and screen-up maps
#: ``(x, y, z)`` to ``(−x, −y, z)``. Z stays up and handedness is kept.
#:
#:   - front  (from −Y, looking along +Y)  → (0, +1, 0)
#:   - top    (from +Z, looking along −Z)  → (0, 0, −1)
#:   - right  (from +X, looking along −X)  → (−1, 0, 0)
#:
#: The right view is the one *the front view's observer* would get by
#: walking to their own right. That observer stands at −Y looking along
#: +Y with Z up, so their right hand points along world **+X**. The
#: 2026-09-07 observer stood at +Y, so their right was −X; that map was
#: correct for the convention it stated, and Andrew ruled the convention
#: itself should match FreeCAD, NX and Fusion before the public release.
#: The in-repo sheets were converted in place. There is no version
#: field: there are no ``.kendraw`` files outside the repo.
#:
#: A raw ``look_dir=`` tuple keeps its world meaning. The ±Z screen
#: fallback in ``screen_right`` follows the same up as the table.
PROJECTION_DIRECTIONS: dict = {
    'front':  (0.0, +1.0,  0.0),
    'back':   (0.0, -1.0,  0.0),
    'top':    (0.0,  0.0, -1.0),
    'bottom': (0.0,  0.0, +1.0),
    'right':  (-1.0, 0.0,  0.0),
    'left':   (+1.0, 0.0,  0.0),
    'iso':    (-0.5774, +0.5774, -0.5774),  # (-1, +1, -1) / √3
}


#: ``ViewCircle.resolve()`` requires the face's axis to be parallel to
#: the view's look direction within this tolerance (absolute dot
#: product). 0.9999 ≈ within 0.81° — tight enough to reject visibly
#: elliptical projections, loose enough to absorb OCC floating-point
#: noise on axis-aligned holes.
_CIRCLE_AXIS_PARALLEL_TOL: float = 0.9999

#: ``endpoint`` axis fallback is only for an edge-on hole (axis
#: perpendicular to the look direction). |axis · look| above this
#: is not edge-on — a top-view bore stays on its circle polylines.
_EDGE_ON_AXIS_MAX_DOT: float = 0.1


# ── ViewPoint ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ViewPoint:
    """A point in a view, identified symbolically rather than by coordinates.

    The whole reason we go through named faces instead of raw coords:
    when the underlying part edits, the (x, y) shifts but the symbolic
    reference still makes sense. A ``LinearDimension`` holding two
    ``ViewPoint``s keeps its semantic meaning even after a part edit.

    Three components:
      ``view``     — the ``OrthographicView`` this point lives in
      ``geom_ref`` — the ``NamedFace`` (or future ``NamedEdge``) being
                     referenced
      ``at``       — which point on the geometry: ``'centroid'`` (face
                     center), ``'corner_<i>'`` (face corner by index),
                     and ``'start'`` / ``'end'`` (edge endpoints, when
                     NamedEdge arrives).

    Resolution is lazy: ``resolve()`` triggers the HLR computation
    (cached on the view) and returns the actual 2D point. This means
    constructing a ViewPoint is free — only the eventual render or
    explicit ``resolve()`` call pays for OCC.
    """

    view: 'OrthographicView'
    geom_ref: 'NamedFace'           # NamedEdge will be allowed in D3
    at: str = 'centroid'

    def resolve(self) -> tuple:
        """Return the 2D (x, y) point this ViewPoint refers to.

        Triggers the view's HLR pipeline on first call (cached after).
        Raises if the geometry reference doesn't resolve in this view.
        """
        return self.view._resolve_geom_point(self.geom_ref, self.at)


# ── ViewCircle ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ViewCircle:
    """A circle in a view, identified symbolically by the cylindrical
    or conical NamedFace it bounds.

    Same lazy-resolution pattern as ``ViewPoint``: holds a reference
    to the view and the NamedFace, resolves to a (centre, radius)
    pair at render time. Used by ``RadialDimension`` /
    ``DiametralDimension`` to anchor dimension graphics to a feature
    that survives part edits.

    Three components:
      ``view``     — the ``OrthographicView`` this circle lives in
      ``geom_ref`` — the ``NamedFace`` for a cylindrical or conical
                     surface. The face's 3D axis must be parallel to
                     the view's look direction for the projection to
                     be a true circle (rather than an ellipse — the
                     ``RadialDimension`` raises if the angle exceeds
                     the parallel-tolerance, since dimensioning an
                     ellipse with a radial callout is wrong).

    Resolution returns ``(centre_2d, radius_mm)``:
      - ``centre_2d`` is the projected centre in view-frame mm
        (lower-left origin), same coordinate system as ``ViewPoint``.
      - ``radius_mm`` is the cylinder/cone-section radius in mm,
        which is also the radius of the projected circle when the
        axis is parallel to the look direction.
    """

    view: 'OrthographicView'
    geom_ref: 'NamedFace'

    def resolve(self) -> tuple:
        """Return ``(centre_2d, radius_mm)`` for the circle.

        Triggers the view's HLR pipeline on first call (cached after).
        Raises if the geometry reference isn't a cylindrical / conical
        face, or doesn't bind in this view, or its axis isn't parallel
        to the look direction.
        """
        return self.view._resolve_circle(self.geom_ref)


# ── ViewFace ──────────────────────────────────────────────────────────────────

#: ``FaceRegion.source`` when the region came from the view's HLR
#: ``face_to_polylines`` map — the face contributed visible projected
#: geometry to this camera angle.
FACE_REGION_FROM_POLYLINES: str = 'polylines'

#: ``FaceRegion.source`` when the region was built by projecting the
#: face's ``NamedEdge`` endpoints instead. This is the fallback for a
#: face that is edge-on or back-facing in this view and therefore has
#: no entry in ``face_to_polylines``.
FACE_REGION_FROM_EDGES: str = 'edges'

#: Cross-product and ray-parameter tolerance for the region hull.
#: Projected coordinates are millimetres on a sheet and the points
#: arrive deduplicated at 0.01 mm, so anything this small is
#: floating-point noise rather than geometry.
_HULL_EPS: float = 1e-12


@dataclass(frozen=True)
class FaceRegion:
    """Where a face lands in a view, and how that was worked out.

    ``points`` are the distinct projected vertices in view-local mm,
    deduplicated with the same 0.01 mm tolerance ``_corners_of_polylines``
    uses and kept in traversal order. Flat points rather than polylines
    because the two resolution paths cannot both produce polylines: the
    HLR path has real ones, the NamedEdge fallback has only endpoints.
    Everything D5.3 needs — a leader attachment point and an extent —
    comes from the points, so the region does not pretend to know an
    outline it may not have.

    ``source`` is ``FACE_REGION_FROM_POLYLINES`` or
    ``FACE_REGION_FROM_EDGES``. It is on the region rather than hidden
    inside the resolver because "did this anchor need the fallback"
    is a question tests and diagnostics genuinely ask — this seat has
    now hit the edge-on face three times (PRs #16, #23, #29).
    """

    points: tuple
    source: str

    def __post_init__(self):
        object.__setattr__(self, 'points', tuple(tuple(p) for p in self.points))
        if not self.points:
            raise ValueError('A FaceRegion needs at least one projected point.')
        if self.source not in (FACE_REGION_FROM_POLYLINES, FACE_REGION_FROM_EDGES):
            raise ValueError(
                f'FaceRegion source must be '
                f'{FACE_REGION_FROM_POLYLINES!r} or {FACE_REGION_FROM_EDGES!r}, '
                f'got {self.source!r}.')

    @property
    def bbox(self) -> tuple:
        """``(xmin, ymin, xmax, ymax)`` over the region's points."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return (min(xs), min(ys), max(xs), max(ys))

    @property
    def centroid(self) -> tuple:
        """The bbox centre — the same definition ``ViewPoint(at='centroid')``
        uses, so a frame's leader and a dimension's anchor on the same
        face agree about where that face is."""
        xmin, ymin, xmax, ymax = self.bbox
        return ((xmin + xmax) / 2.0, (ymin + ymax) / 2.0)

    @property
    def hull(self) -> tuple:
        """The region's points in convex position, counter-clockwise.

        Monotone chain. The region deliberately does not know its
        outline — see the class docstring; the fallback path has only
        endpoints — and the hull is the most it can honestly say about
        where the face's boundary runs.
        """
        pts = sorted(set(self.points))
        if len(pts) <= 2:
            return tuple(pts)

        def half(seq):
            out = []
            for p in seq:
                while len(out) >= 2:
                    (ax, ay), (bx, by) = out[-2], out[-1]
                    cross = (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)
                    if cross > _HULL_EPS:
                        break
                    out.pop()
                out.append(p)
            return out

        lower, upper = half(pts), half(reversed(pts))
        return tuple(lower[:-1] + upper[:-1])

    @property
    def is_edge_on(self) -> bool:
        """True when the face projects to a line, or to a point.

        A face parallel to the look direction has no area in this view,
        so its hull is a segment. That is exactly the case where
        ``centroid`` already lies *on* the feature.
        """
        return len(self.hull) < 3

    def boundary_point_toward(self, target: tuple) -> tuple:
        """Where a leader coming from ``target`` should land, view-local mm.

        **On the feature, not inside it.** Y14.5 §4.3 puts a datum
        feature symbol on the outline of the feature or on an extension
        line of it. A leader that stops in the middle of a projected
        face identifies the outline it stopped inside — which on a plate
        is shared by every face that projects to it. On the released
        ``bracket_gdt`` sheet, datum A (``Boss1.bottom``, back-facing)
        and the flatness frame (``Boss1.top``, front-facing) resolved to
        the **same point**, the plate's centre, with A's leader crossing
        the whole part to reach it. `docs/STATUS.md` §4 item 21.

        So: cast a ray from the centroid toward the symbol and return
        where it leaves the hull. An **edge-on** region is returned
        unchanged, because its centroid is already on the feature — which
        is why datums B and C on that sheet always looked right where A
        did not, and why this leaves them where they are.

        ``target`` is view-local. Falls back to the centroid when the ray
        degenerates (``target`` sitting on the centroid) or misses, so a
        caller is never handed nothing.
        """
        centre = self.centroid
        if self.is_edge_on:
            return centre

        dx, dy = target[0] - centre[0], target[1] - centre[1]
        if abs(dx) < _HULL_EPS and abs(dy) < _HULL_EPS:
            return centre

        hull = self.hull
        nearest = None
        for i, (ax, ay) in enumerate(hull):
            bx, by = hull[(i + 1) % len(hull)]
            ex, ey = bx - ax, by - ay
            den = dx * ey - dy * ex
            if abs(den) < _HULL_EPS:
                continue                      # ray parallel to this side
            t = ((ax - centre[0]) * ey - (ay - centre[1]) * ex) / den
            u = ((ax - centre[0]) * dy - (ay - centre[1]) * dx) / den
            if t > _HULL_EPS and -_HULL_EPS <= u <= 1.0 + _HULL_EPS:
                if nearest is None or t < nearest:
                    nearest = t
        if nearest is None:
            return centre
        return (centre[0] + nearest * dx, centre[1] + nearest * dy)


@dataclass(frozen=True)
class ViewFace:
    """A *surface* in a view, identified symbolically by its NamedFace.

    The third member of the ``ViewPoint`` / ``ViewCircle`` family, and
    the one a feature control frame anchors to when the tolerance
    applies to a surface rather than to a feature of size (design doc
    D5-2). A frame never anchors to a bare point, so ``ViewPoint`` is
    the wrong type for it however convenient it would be.

    Resolution is lazy and two-stage, and the second stage is the point
    of the class:

      1. The view's HLR ``face_to_polylines`` map, when the face
         contributed visible geometry.
      2. Failing that, the face's ``NamedEdge``s, projected directly
         from 3D. This bypasses HLR visibility entirely, exactly as the
         autodim span rules do (PR #23), so a face that is edge-on or
         back-facing in this view still yields a region.

    Only when both fail does ``resolve()`` raise ``UnboundFaceError``,
    which ``Backend.render`` turns into a recorded skip.
    """

    view: 'OrthographicView'
    geom_ref: 'NamedFace'

    def resolve(self) -> FaceRegion:
        """Return the ``FaceRegion`` this ViewFace refers to.

        Triggers the view's HLR pipeline on first call (cached after)
        when the polyline path is taken; the edge fallback does not
        need HLR to have run.
        """
        return self.view._resolve_face_region(self.geom_ref)

    def attach_point(self, toward: tuple = None) -> tuple:
        """The view-local point a leader should land on.

        With ``toward`` — the symbol's own position, view-local — the
        leader lands **on the feature's boundary**, on the side the
        symbol comes from. ``FaceRegion.boundary_point_toward`` carries
        why the centroid is the wrong answer for a face with area and
        still the right one for an edge-on face.

        Without it, the centroid, unchanged: a caller that does not know
        where its symbol sits cannot do better. The argument is optional
        so the rule lives in the region and not in each annotation.
        """
        region = self.resolve()
        if toward is None:
            return region.centroid
        return region.boundary_point_toward(toward)

    def attach_on_sheet(self, symbol_pos: tuple = None,
                        default_offset: tuple = (0.0, 0.0)) -> tuple:
        """Sheet mm in, sheet mm out: where this face's leader lands.

        The whole round trip in one place, because both callers wanted
        it and neither wanted to know about the view's frame:
        ``symbol_pos`` is where the symbol sits on the sheet, the answer
        is where its leader should touch the face.

        ``symbol_pos=None`` means the author placed nothing, so the
        symbol will end up at the attachment plus ``default_offset``.
        That is a circle — the offset is measured from the answer — and
        it is broken the way it reads: aim at the centroid-plus-offset,
        which is the direction the symbol is going to be in, and let the
        boundary point fall out of that. One iteration is enough because
        the offset decides a *direction* and the direction does not
        change when the origin slides along it.
        """
        region = self.resolve()
        if symbol_pos is None:
            centre = self.view.to_sheet(region.centroid)
            symbol_pos = (centre[0] + default_offset[0],
                          centre[1] + default_offset[1])
        return self.view.to_sheet(
            self.attach_point(toward=self.view.from_sheet(tuple(symbol_pos))))


# ── OrthographicView ──────────────────────────────────────────────────────────

def _is_edge_like(geom_ref) -> bool:
    """True for anything ``_resolve_edge_point`` can work with.

    ``NamedEdge`` is the usual one, and an ``isinstance`` check covered
    it until D6. ``AssemblyView`` wraps each edge in an ``InstanceEdge``
    so the fallback resolves at the instance's pose rather than at its
    part's origin, and that wrapper is deliberately not a ``NamedEdge``
    subclass — a NamedEdge owns an OCC edge and a cache, and an instance
    wrapper owns neither.

    Without this, a wrapped edge fell through to the *face* branch and
    raised "no projected polylines for face 'hull:Hull.lateral_2.edge_0'"
    — an edge identifier inside a message about faces, which is what
    gave it away. Found by rendering a ballooned assembly, not by a
    test: the wrapper's own tests exercised it directly and never went
    through the view.

    Asking for the three properties rather than for a type keeps the
    import direction clean: ``view.assembly`` imports this module, so
    this module cannot import it back.
    """
    return all(hasattr(geom_ref, name)
               for name in ('start', 'end', 'midpoint'))


@dataclass
class OrthographicView(View):
    """A standard orthographic projection (top / front / right / etc.)
    of a Part onto the drawing sheet.

    Parameters
    ----------
    part
        The Part to project. Must have a valid feature tree —
        projection runs ``FeatureEvaluator(part).evaluate()`` internally.
    projection
        One of the seven canonical view names: ``'front'``, ``'back'``,
        ``'top'``, ``'bottom'``, ``'right'``, ``'left'``, ``'iso'``.
        Determines the camera direction via ``PROJECTION_DIRECTIONS``.
    pos
        Where the view sits on the sheet, in millimeters, lower-left
        origin (engineering convention; the SVG backend flips at render
        time).
    scale
        Optional per-view scale override. ``None`` means inherit from
        the drawing's ``Sheet.scale``.
    look_dir
        Explicit camera direction, bypassing ``projection``. Use when
        you need a non-standard angle. If both ``projection`` and
        ``look_dir`` are given, ``look_dir`` wins.

    Notes
    -----
    The HLR result is cached on the view (in ``_hidden_line_data``).
    Calling ``view.endpoint(...)`` on the same view multiple times
    pays the OCC cost only once. The cache is cleared by mutating
    ``_hidden_line_data = None``; we don't yet expose that publicly
    because Part edits propagate via the user re-running the
    ``.kendraw`` rather than via in-place mutation.
    """

    part: 'Part'                                = None
    projection: str                             = 'front'
    pos: tuple                                  = (0.0, 0.0)
    scale: Optional[float]                      = None
    look_dir: Optional[tuple]                   = None

    # Cached HLR result. Populated on first geometry access; None until
    # then. Not a dataclass field that participates in equality / repr
    # because it's derived state, not configuration.
    _hidden_line_data: Optional[HiddenLineData] = field(
        default=None, repr=False, compare=False,
    )
    #: Breaks in source-local mm. Empty means the view is not broken.
    _breaks: list = field(default_factory=list, repr=False, compare=False)
    #: One crop profile, or None.
    _crop: object = field(default=None, repr=False, compare=False)
    #: Unbroken, uncropped HLR. Display data lives on ``_hidden_line_data``.
    _source_hlr: Optional[HiddenLineData] = field(
        default=None, repr=False, compare=False,
    )
    #: ``effective_scale`` used the last time break/crop was applied.
    _break_crop_scale: Optional[float] = field(
        default=None, init=False, repr=False, compare=False,
    )

    def __post_init__(self):
        if self.part is None:
            raise ValueError(
                'OrthographicView requires a part. '
                'Construct with: OrthographicView(part, projection=..., pos=...).'
            )
        # Validate projection name unless an explicit look_dir is supplied.
        if self.look_dir is None:
            if self.projection not in PROJECTION_DIRECTIONS:
                raise ValueError(
                    f'OrthographicView projection must be one of '
                    f'{sorted(PROJECTION_DIRECTIONS)}, got {self.projection!r}. '
                    f'Or pass look_dir=(x, y, z) for a custom direction.'
                )
        # Normalize pos to a tuple
        self.pos = tuple(self.pos)
        # ...and scale to a multiplier, so a '1:2' string works here as
        # it does on Sheet. See View._normalise_scale.
        self._normalise_scale()

    @property
    def effective_look_dir(self) -> tuple:
        """The actual camera direction used: ``look_dir`` if set, otherwise
        the direction derived from ``projection``."""
        if self.look_dir is not None:
            return tuple(self.look_dir)
        return PROJECTION_DIRECTIONS[self.projection]

    # ── HLR access ───────────────────────────────────────────────────────────

    def hidden_line_data(self) -> HiddenLineData:
        """Return the HLR result for this view, computing it on first call.

        Subsequent calls return the cached value. The cache is per-view
        — switching projection on the same Part means a fresh HLR run.
        A break or a crop is applied to a copy; the source projection
        stays on ``_source_hlr`` so a later ``add_break`` can re-apply
        and so a dimension across a break still reads the model length.
        """
        if self._hidden_line_data is None:
            source = self._source_hlr
            if source is None:
                source = project_part(
                    self.part,
                    self.effective_look_dir,
                    x_direction=self.projection_x_direction(),
                )
            self._store_projected(source)
        else:
            self._refresh_break_crop_if_scale_changed()
        return self._hidden_line_data

    def add_break(self, direction, start, end, *, style='zigzag', gap=3.0):
        """Remove the span ``[start, end]`` along ``direction`` ('x' or 'y').

        Coordinates are view-local millimetres (the HLR frame). The
        remaining pieces slide together, leaving ``gap`` millimetres
        and a pair of break marks (``zigzag`` long break, ``freehand``
        short break, or ``straight``). ``gap`` is sheet millimetres.
        Dimension values stay the model length.

        Returns this view. Invalid breaks raise ``InvalidBreakError``.
        """
        from kenforma.drawing.view.break_crop import validate_break

        built = validate_break(
            direction, start, end, style=style, gap=gap,
            existing=self._breaks,
        )
        self._breaks.append(built)
        self._reapply_break_crop()
        return self

    def crop(self, *, rectangle=None, circle=None, style='freehand'):
        """Clip this view to a closed rectangle or circle.

        ``rectangle=(xmin, ymin, xmax, ymax)`` or
        ``circle=((cx, cy), radius)``, in view-local millimetres.
        The cut edge is the sheet standard's short-break line
        (``freehand``), or a zigzag when asked. Replaces a crop that
        is already on the view. Returns this view. Invalid profiles
        raise ``InvalidCropError``.
        """
        from kenforma.drawing.view.break_crop import validate_crop

        self._crop = validate_crop(
            rectangle=rectangle, circle=circle, style=style)
        self._reapply_break_crop()
        return self

    def to_source_local(self, point) -> tuple:
        """Display-local millimetres back to the unbroken projection."""
        from kenforma.drawing.view.break_crop import source_point

        return source_point(point, self._scaled_breaks())

    def to_display_local(self, point) -> tuple:
        """Unbroken projection millimetres into the drawn view."""
        from kenforma.drawing.view.break_crop import display_point

        return display_point(point, self._scaled_breaks())

    def _scaled_breaks(self) -> tuple:
        """``self._breaks`` with gaps in view-local millimetres."""
        from kenforma.drawing.view.break_crop import _local_breaks

        if not self._breaks:
            return ()
        return _local_breaks(self._breaks, self.effective_scale)

    def _store_projected(self, data: HiddenLineData) -> HiddenLineData:
        """Keep ``data`` as the source and cache the display copy."""
        from kenforma.drawing.view.break_crop import apply_break_crop

        self._source_hlr = data
        self._hidden_line_data = apply_break_crop(
            data, self._breaks, self._crop, scale=self.effective_scale,
        )
        self._break_crop_scale = self.effective_scale
        return self._hidden_line_data

    def _refresh_break_crop_if_scale_changed(self) -> None:
        """Re-apply break/crop when sheet placement or scale changed.

        Gap and freehand cut-edge sizes are sheet mm divided by
        ``effective_scale``. Cropping before ``Drawing.view()`` used
        to bake those at 1.0 and keep them after a 1:2 sheet stamp.
        """
        if not self._breaks and self._crop is None:
            self._break_crop_scale = self.effective_scale
            return
        if self._source_hlr is None and self._hidden_line_data is None:
            return
        recorded = self._break_crop_scale
        scale = self.effective_scale
        if recorded is not None and abs(recorded - scale) <= 1e-12:
            return
        self._reapply_break_crop()

    def _on_sheet_scale(self) -> None:
        self._refresh_break_crop_if_scale_changed()

    def _reapply_break_crop(self) -> None:
        """Invalidate display data, or apply now when a source exists."""
        if self._hidden_line_data is not None and self._source_hlr is None:
            self._source_hlr = self._hidden_line_data
        if self._source_hlr is not None:
            self._store_projected(self._source_hlr)
        else:
            self._hidden_line_data = None

    def projection_x_direction(self):
        """World direction of this view's sheet +X, or None.

        None keeps ``screen_right`` — the frame every principal view
        uses. ``AuxiliaryView`` returns the direction that leaves the
        fold line unrotated relative to the parent.
        """
        return None

    def projector(self):
        """The HLR projector this view's coordinates are measured in."""
        from kenforma.drawing.view._hidden_line import projector_for
        return projector_for(
            self.effective_look_dir,
            x_direction=self.projection_x_direction(),
        )

    # ── ViewPoint construction ───────────────────────────────────────────────

    def endpoint(self, geom_ref, at: str = 'centroid') -> ViewPoint:
        """Construct a ``ViewPoint`` referencing ``geom_ref`` at position ``at``.

        This method returns a lightweight ``ViewPoint``; it does NOT
        immediately run HLR. The 2D coordinate is resolved lazily by
        ``ViewPoint.resolve()`` (or implicitly at render time).

        Parameters
        ----------
        geom_ref
            A ``NamedFace`` or ``NamedEdge`` from this view's part.
            NamedEdges are obtained via ``named_face.edges`` (lazy
            property on NamedFace, added in Phase D3 Thread A2).
        at
            Where on the geometry the point sits:

            For a NamedFace:
              - ``'centroid'``   — center of projected polylines
              - ``'corner_<i>'`` — face corners by traversal order

            For a NamedEdge:
              - ``'start'``    — edge's start vertex (3D, projected)
              - ``'end'``      — edge's end vertex
              - ``'midpoint'`` — point halfway along the edge

            Out-of-range or unrecognized values raise
            ``UnknownEndpointError`` at resolve time.

        Returns
        -------
        ViewPoint
            A symbolic reference. ``ViewPoint.resolve()`` returns the
            actual (x, y); ``ViewPoint.view`` is this view;
            ``ViewPoint.geom_ref`` is ``geom_ref``.
        """
        return ViewPoint(view=self, geom_ref=geom_ref, at=at)

    def circle(self, geom_ref) -> 'ViewCircle':
        """Return a ``ViewCircle`` for a cylindrical or conical
        NamedFace projected through this view.

        The face's axis must be parallel to the view's look direction
        for the projection to be a circle (rather than an ellipse).
        ``ViewCircle.resolve()`` raises ``ValueError`` at render time
        if the angle exceeds tolerance — a defensive check, since a
        radial dimension on an elliptical projection would be wrong.

        Parameters
        ----------
        geom_ref
            A ``NamedFace`` whose underlying OCC surface is a cylinder
            or cone. Typically obtained via
            ``part.named_faces()[i]`` or
            ``part.holes['BoreA'].cylindrical_face``.

        Returns
        -------
        ViewCircle
            A symbolic reference. ``ViewCircle.resolve()`` returns
            ``(centre_2d, radius_mm)`` at render time.
        """
        return ViewCircle(view=self, geom_ref=geom_ref)

    def face(self, geom_ref) -> 'ViewFace':
        """Return a ``ViewFace`` for a NamedFace projected through this view.

        The anchor a feature control frame uses when its tolerance
        applies to a surface (design doc D5-2). Like ``endpoint`` and
        ``circle``, this is free — no HLR runs until
        ``ViewFace.resolve()`` is called or the frame renders.

        Parameters
        ----------
        geom_ref
            A ``NamedFace`` from this view's part. Unlike ``circle``,
            no restriction on the surface kind: a frame can qualify a
            plane, a cylinder or anything else.

        Returns
        -------
        ViewFace
            A symbolic reference resolving to a ``FaceRegion``.
        """
        return ViewFace(view=self, geom_ref=geom_ref)

    # ── View-local → sheet coordinates ───────────────────────────────────────

    def from_sheet(self, point: tuple) -> tuple:
        """The inverse of ``to_sheet``: sheet mm back to view-local mm.

        Added because an annotation knows where *it* sits in sheet
        coordinates and has to say so in the view's frame to ask which
        way its leader is coming from. ``to_sheet`` could not answer in
        that direction.
        """
        data = self.hidden_line_data()
        if data.bbox is None:
            raise UnboundFaceError(
                f'View {self.projection!r} projected no visible geometry, so '
                f'there is no bounding box to position against.')
        xmin, ymin, xmax, ymax = data.bbox
        bx = (xmin + xmax) / 2.0
        by = (ymin + ymax) / 2.0
        scale = self.effective_scale
        px, py = self.pos
        return ((point[0] - px) / scale + bx,
                (point[1] - py) / scale + by)

    def to_sheet(self, point: tuple) -> tuple:
        """Map a view-local mm point onto the sheet, in sheet mm.

        Mirrors the transform the backends wrap each view group in::

            translate(pos.x, pos.y)  scale(scale)  translate(-bbox.cx, -bbox.cy)

        so an annotation computing its own geometry lands where the
        projected geometry actually is. It lives on the view because
        the view owns both halves of the transform (its ``pos`` and its
        HLR bbox); before this, every annotation module re-derived it.
        """
        data = self.hidden_line_data()
        if data.bbox is None:
            raise UnboundFaceError(
                f'View {self.projection!r} projected no visible geometry, so '
                f'there is no bounding box to position against. Nothing '
                f'anchored in this view can be placed.'
            )
        xmin, ymin, xmax, ymax = data.bbox
        bx = (xmin + xmax) / 2.0
        by = (ymin + ymax) / 2.0
        scale = self.effective_scale
        px, py = self.pos
        return ((point[0] - bx) * scale + px,
                (point[1] - by) * scale + py)

    # ── Internal: resolve a ViewPoint to coordinates ─────────────────────────

    def _resolve_geom_point(self, geom_ref, at: str) -> tuple:
        """Look up the (x, y) for a (geom_ref, at) pair against the
        cached HLR data. Triggers HLR on first call.

        Returns the resolved 2D point in view-local coordinates (mm,
        engineering convention — lower-left origin, Y up). The caller
        (typically an annotation render) adds ``self.pos`` to land it
        on the sheet.

        Dispatch:
          - ``NamedFace``  — bin its projected polylines, pick a point
                              by ``at`` (``centroid`` / ``corner_<i>``)
          - ``NamedEdge``  — read the OCC edge's 3D point per ``at``
                              (``start`` / ``end`` / ``midpoint``),
                              project through the view's projector to 2D.
                              Edges aren't restricted to faces appearing
                              in face_to_polylines — they have an OCC
                              edge attached at construction by
                              ``NamedFace.edges`` and resolve geometrically.

        Raises
        ------
        UnboundFaceError
            ``geom_ref`` is a NamedFace with no projected polylines
            under that name or an alongside sibling. An edge-on
            cylindrical hole/bore ``centroid`` resolves from the
            axis even when polylines exist; other cylindrical
            faces (fillets, cones) and ``corner_N`` do not.
        UnknownEndpointError
            ``at`` isn't a recognized selector for the geom_ref type.
        """
        # Dispatch on what geom_ref can answer, not only on what it is.
        from kenforma.geometry.edge import NamedEdge
        if isinstance(geom_ref, NamedEdge) or _is_edge_like(geom_ref):
            return self._resolve_edge_point(geom_ref, at)

        data = self.hidden_line_data()
        source = self._source_hlr
        # A break rewrites display polylines (and can drop a face
        # binding). The named face still means the unbroken projection;
        # map that point into the drawn view.
        use_source = (
            source is not None
            and source is not data
            and bool(self._breaks)
        )
        lookup = source if use_source else data
        polylines = lookup.face_to_polylines.get(geom_ref, [])
        if at == 'centroid':
            # Edge-on hole/bore: one generator (or a sibling with
            # only one) would pull the polyline centroid off the
            # axis. Always use the V-range axis midpoint so
            # endpoint(Hole.bore) == endpoint(Hole.wall). corner_N
            # does not take this path — it needs projected corners.
            point = self._centroid_from_bound_surface(geom_ref, lookup)
            if point is not None:
                if use_source:
                    return self._display_from_source(point)
                return point
        if not polylines and hole_bore_role(geom_ref):
            # Invert bins one name per OCC face (``.bore`` sorts
            # first). ViewCircle already recovers the role sibling;
            # a top-view Hole.wall circle lives under Hole.bore.
            # Stem match is only for that role pair — Boss1.bottom
            # must not steal Boss1.top (D5.3 anchoring boundary).
            sibling = alongside_bound_value(
                lookup.face_to_polylines, geom_ref)
            if sibling:
                polylines = sibling
        if not polylines:
            face_name = getattr(geom_ref, 'identifier', repr(geom_ref))
            raise UnboundFaceError(
                f'No projected polylines for face {face_name!r} in this '
                f'view (projection={self.projection!r}). Either the face '
                f'is hidden from this camera angle, or named-face binding '
                f"didn't resolve (see docs/phase-d2-drawings-design.md R1)."
            )

        if at == 'centroid':
            point = _centroid_of_polylines(polylines)
        elif at.startswith('corner_'):
            try:
                idx = int(at.split('_', 1)[1])
            except (ValueError, IndexError):
                raise UnknownEndpointError(
                    f"'at' value {at!r} not recognized. "
                    f"Use 'centroid' or 'corner_<i>'."
                )
            corners = _corners_of_polylines(polylines)
            if 0 <= idx < len(corners):
                point = corners[idx]
            else:
                raise UnknownEndpointError(
                    f'corner_{idx} out of range; face has {len(corners)} '
                    f'corner candidates.'
                )
        else:
            raise UnknownEndpointError(
                f"'at' value {at!r} not recognized. "
                f"D2 supports 'centroid' and 'corner_<i>'."
            )
        if use_source:
            return self._display_from_source(point)
        return point

    def _centroid_from_bound_surface(self, named_face, data) -> tuple | None:
        """Project an edge-on hole/bore axis midpoint, or return None.

        Scoped to a cylindrical ``.wall`` / ``.bore`` whose axis is
        perpendicular to the look direction. Cone V runs along the
        generatrix, not the axis, so a countersink is left unbound
        rather than landing off mid-depth. A fillet or a hidden
        boss stays ``UnboundFaceError``. The point is the axis at
        mid-V of the face (not ``Axis().Location()``, the frame
        origin on a sketch plane).
        """
        if not _occ_available():
            raise HLRUnavailableError(
                'pythonocc-core is required for HLR projection.'
            )
        if not hole_bore_role(named_face):
            return None

        occ_face = data.face_to_occ_face.get(named_face)
        if occ_face is None:
            occ_face = alongside_bound_value(
                data.face_to_occ_face, named_face)
        if occ_face is None:
            return None

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.gp import gp_Pnt

        surf = BRepAdaptor_Surface(occ_face)
        if surf.GetType() != GeomAbs_Cylinder:
            return None
        axis = surf.Cylinder().Axis()

        direc = axis.Direction()
        look = self.effective_look_dir
        dot = abs(
            direc.X() * look[0]
            + direc.Y() * look[1]
            + direc.Z() * look[2]
        )
        if dot > _EDGE_ON_AXIS_MAX_DOT:
            return None

        loc = axis.Location()
        vmid = 0.5 * (surf.FirstVParameter() + surf.LastVParameter())
        axis_point = gp_Pnt(
            loc.X() + direc.X() * vmid,
            loc.Y() + direc.Y() * vmid,
            loc.Z() + direc.Z() * vmid,
        )
        return _project_point(
            self.projector(),
            gp_Pnt(axis_point.X(), axis_point.Y(), axis_point.Z()),
        )

    def _resolve_edge_point(self, named_edge, at: str) -> tuple:
        """Resolve a NamedEdge's 2D coordinates for a given ``at`` selector.

        Steps:
          1. Get the edge's 3D point in millimetres from the NamedEdge
             (``.start``, ``.end``, or ``.midpoint``).
          2. Build an ``HLRAlgo_Projector`` from this view's look_dir
             (matching the one used by HLR for the view's polylines).
          3. Project the 3D point through to 2D via ``_project_point``.
          4. Return the (x, y) tuple.

        Unlike NamedFace resolution, NamedEdge resolution doesn't
        require HLR to have run — it goes directly from the edge's
        OCC TopoDS_Edge to its 3D point to the 2D projection. This
        means edges can be resolved even on faces hidden from the
        camera, which is the right behavior: a dimension anchor
        usually wants the geometric position regardless of visibility.
        """
        # Step 1: 3D point from the edge.
        if at == 'start':
            p3d = named_edge.start
        elif at == 'end':
            p3d = named_edge.end
        elif at == 'midpoint':
            p3d = named_edge.midpoint
        else:
            raise UnknownEndpointError(
                f"'at' value {at!r} not recognized for a NamedEdge. "
                f"Use 'start', 'end', or 'midpoint'."
            )

        # Step 2 + 3: HLR's own projector, not a fresh one built to
        # match it. The comment here used to say "matching the one used
        # by HLR", which was the intent and not something the code
        # enforced — see projector_for.
        from OCC.Core.gp import gp_Pnt

        # The view's own projector, so an auxiliary frame and the
        # edge anchors on it are the same 2D space.
        pnt = gp_Pnt(*p3d)
        return self._display_from_source(
            _project_point(self.projector(), pnt))

    def _resolve_face_region(self, named_face) -> 'FaceRegion':
        """Resolve a ``ViewFace`` to a ``FaceRegion``, HLR first, edges after.

        Stage 1 — ``face_to_polylines``. When the face contributed
        visible projected geometry to this camera angle, its region is
        the distinct vertices of those polylines.

        Stage 2 — the ``NamedEdge`` fallback. A face parallel to the
        look direction projects to a line and has no polyline entry; a
        back-facing one has none in any view. Both are ordinary, and
        both used to mean "no anchor here": PR #16 lost four bracket
        dimensions to the first, PR #29 lost the coffee mug's only
        dimension to a face that had been consumed outright. So rather
        than asking HLR twice, this stage projects the face's bounding
        edges straight from 3D — the same geometric resolution the
        autodim span rules use (PR #23), with no visibility lookup at
        all.

        A face with neither is genuinely unanchorable — it is not in
        the B-rep, or never bound. That raises ``UnboundFaceError``,
        which ``Backend.render`` records as a skip so the sheet still
        renders and the loss shows up in the export warnings.
        """
        data = self.hidden_line_data()
        polylines = data.face_to_polylines.get(named_face, [])
        if polylines:
            return FaceRegion(
                points=tuple(_corners_of_polylines(polylines)),
                source=FACE_REGION_FROM_POLYLINES,
            )

        # Stage 2: the edges. ``NamedFace.edges`` returns [] rather than
        # raising when the registry has no part back-reference or the
        # matcher could not bind, so an empty list here means "no
        # fallback available", not "an error occurred".
        edges = list(getattr(named_face, 'edges', ()) or ())
        face_name = getattr(named_face, 'identifier', repr(named_face))
        if not edges:
            raise UnboundFaceError(
                f'No projected polylines for face {face_name!r} in this view '
                f'(projection={self.projection!r}), and the face has no '
                f'NamedEdges to fall back on. Either the face is not in the '
                f"B-rep at all (consumed by a boolean), or named-face binding "
                f"didn't resolve (see docs/phase-d2-drawings-design.md R1)."
            )

        points: list = []
        for edge in edges:
            for at in ('start', 'end'):
                points.append(self._resolve_geom_point(edge, at))
        return FaceRegion(
            points=tuple(_dedup_points(points)),
            source=FACE_REGION_FROM_EDGES,
        )

    def _resolve_circle(self, named_face) -> tuple:
        """Resolve a ``ViewCircle`` to ``(centre_2d, radius_mm)``.

        Pipeline:
          1. Look up the OCC face for ``named_face`` via the HLR run's
             ``face_to_occ_face`` mapping. Raises ``UnboundFaceError``
             if the face isn't bound (same condition as
             ``_resolve_geom_point`` for the face-centroid case).
          2. Query ``BRepAdaptor_Surface`` for the face's geometric
             kind. Cylindrical and conical faces are supported;
             everything else raises ``ValueError``.
          3. Verify the face's axis is parallel to the view's look
             direction (within ``_CIRCLE_AXIS_PARALLEL_TOL`` of unit
             dot product). If not, the projection is an ellipse and
             a radial / diametral dimension would be wrong; raise
             ``ValueError``.
          4. Project the axis point through the view's projector to
             get the 2D centre.
          5. Return ``((cx, cy), radius_mm)``.

        Coordinates are in mm (drawing-pipeline convention), in
        view-frame (lower-left origin, pre-scale, pre-pos).
        """
        if not _occ_available():
            raise HLRUnavailableError(
                'pythonocc-core is required for ViewCircle resolution.'
            )

        data = self.hidden_line_data()
        occ_face = data.face_to_occ_face.get(named_face)
        if occ_face is None:
            # A role sitting alongside this name (``.bore`` / ``.wall``)
            # may be the invert winner. Same cylinder; same view.
            occ_face = alongside_bound_value(data.face_to_occ_face,
                                            named_face)
        if occ_face is None:
            face_name = getattr(named_face, 'identifier', repr(named_face))
            raise UnboundFaceError(
                f'No OCC face bound for {face_name!r} in this view '
                f'(projection={self.projection!r}). The face is either '
                f"hidden from this camera angle or didn't bind during HLR."
            )

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Cone
        from OCC.Core.gp import gp_Pnt, gp_Ax2, gp_Dir
        from OCC.Core.HLRAlgo import HLRAlgo_Projector

        surf = BRepAdaptor_Surface(occ_face)
        kind = surf.GetType()
        face_name = getattr(named_face, 'identifier', repr(named_face))

        if kind == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            axis = cyl.Axis()
            axis_point = axis.Location()
            axis_dir   = axis.Direction()
            radius_mm  = cyl.Radius()
        elif kind == GeomAbs_Cone:
            # For a cone, the "circle" depends on the cross-section
            # height. We use the apex as the axis point and the
            # cone's reference radius. Caller should know what they're
            # asking for — dimensioning a conical face radially is
            # less common than a cylinder but still valid (chamfer
            # callout, for instance).
            cone = surf.Cone()
            axis = cone.Axis()
            axis_point = axis.Location()
            axis_dir   = axis.Direction()
            radius_mm  = cone.RefRadius()
        else:
            raise ValueError(
                f'NamedFace {face_name!r} is not cylindrical or conical '
                f'(OCC kind {kind!r}). ViewCircle only supports cylinder '
                f'and cone surfaces.'
            )

        # Verify the axis is parallel to the view's look direction.
        # If not, the projection is an ellipse and a radial dimension
        # would be geometrically wrong.
        look = self.effective_look_dir
        dot = abs(
            axis_dir.X() * look[0]
            + axis_dir.Y() * look[1]
            + axis_dir.Z() * look[2]
        )
        if dot < _CIRCLE_AXIS_PARALLEL_TOL:
            raise ValueError(
                f'NamedFace {face_name!r} axis is not parallel to view '
                f'{self.projection!r}\'s look direction (cos(angle)={dot:.4f}; '
                f'requires >= {_CIRCLE_AXIS_PARALLEL_TOL}). The projection '
                f'is an ellipse, not a circle — radial / diametral '
                f'dimensions are not valid for this view.'
            )

        # Project the axis point to 2D, through the same projector HLR
        # used — see projector_for.
        centre_2d = _project_point(
            self.projector(),
            gp_Pnt(axis_point.X(), axis_point.Y(), axis_point.Z()),
        )
        return (self._display_from_source(centre_2d), radius_mm)

    def _display_from_source(self, point) -> tuple:
        """Map a source-local point, or refuse if it sits in a break."""
        from kenforma.drawing.view.break_crop import point_in_removed_span

        brk = point_in_removed_span(point, self._scaled_breaks())
        if brk is not None:
            raise UnknownEndpointError(
                f'Anchor ({float(point[0]):.3f}, {float(point[1]):.3f}) '
                f'lies in the removed span of the break '
                f'({brk.start:.3f}, {brk.end:.3f}).'
            )
        return self.to_display_local(point)


# ── Errors ────────────────────────────────────────────────────────────────────

class UnboundFaceError(KeyError):
    """A NamedFace wasn't bound to projected geometry in the view.

    Either the face is hidden from this camera angle (no contribution
    to the visible projection), or the HLR face-binding didn't resolve.
    Inherits from KeyError so ``dict.get()``-style code paths still
    work without changes, but has a more specific name for new code.
    """


class UnknownEndpointError(ValueError):
    """An unrecognized ``at`` selector was passed to ``View.endpoint``."""


# ── Geometric helpers (pure functions on polylines) ──────────────────────────

def _centroid_of_polylines(polylines: list) -> tuple:
    """Geometric "center" of a face's projected polylines.

    Defined as the **bbox center** — the midpoint of the smallest
    axis-aligned rectangle containing every polyline vertex. Predictable
    for the common cases:
      - closed rectangle  → dead center
      - circle / arc      → dead center
      - L-shape           → bbox center (not the true centroid, but
                            what a user expects)

    The point-average alternative is sensitive to sample density (a
    polyline with many samples along one edge pulls the average), and
    biased by closed polylines whose endpoints duplicate the start
    vertex. The bbox center sidesteps both issues.

    D3 may introduce a true planar centroid for users who want it,
    but in the meantime ``view.endpoint(face).resolve()`` always
    returns a point inside the face's projection, which is what
    callers actually need.
    """
    if not polylines:
        raise ValueError('Cannot compute centroid of empty polylines.')
    xmin = ymin = float('inf')
    xmax = ymax = float('-inf')
    for polyline in polylines:
        for x, y in polyline:
            if x < xmin: xmin = x
            if y < ymin: ymin = y
            if x > xmax: xmax = x
            if y > ymax: ymax = y
    if xmin == float('inf'):
        raise ValueError('Cannot compute centroid of empty polylines.')
    return ((xmin + xmax) / 2.0, (ymin + ymax) / 2.0)


def _corners_of_polylines(polylines: list) -> list:
    """Return the distinct vertices across all polylines as "corners".

    A face's projection comes back as one or more polylines (Spike 2
    + Commit 3 discretize each HLR edge into ~32 sample points). The
    "corners" of the face — the points a dimension might anchor to —
    are the segment endpoints where one HLR edge meets the next.

    For a sharp-edged feature like the bracket's top face, the
    polylines have very few vertices per edge (just the endpoints).
    For curved features, the polylines have many samples per edge and
    most samples are not corners; in that case use ``at='centroid'``
    instead of ``at='corner_N'``.

    Deduplication tolerance is 0.01 mm — tight enough to keep distinct
    vertices separate even on fine features, wide enough to absorb
    floating-point noise from OCC's coordinate computation.

    Order is the order vertices first appear in the polyline traversal.
    For a single closed polyline ``[A, B, C, D, A]``, the returned
    corners are ``[A, B, C, D]`` (the trailing A is filtered out by
    dedup against the first A).
    """
    vertices: list = []
    for polyline in polylines:
        if len(polyline) < 2:
            continue
        vertices.extend(polyline)
    return _dedup_points(vertices)


#: Two projected points closer than this are the same point. Tight
#: enough to keep distinct vertices separate on fine features, wide
#: enough to absorb OCC's floating-point noise.
_POINT_DEDUP_TOL_MM: float = 0.01


def _dedup_points(points: list) -> list:
    """Distinct points in first-appearance order, within
    ``_POINT_DEDUP_TOL_MM``.

    One rule shared by ``_corners_of_polylines`` and the ``ViewFace``
    edge fallback, so a face's region has the same vertex set whichever
    path resolved it.
    """
    eps2 = _POINT_DEDUP_TOL_MM * _POINT_DEDUP_TOL_MM
    out: list = []
    for point in points:
        if any(_dist2(point, seen) < eps2 for seen in out):
            continue
        out.append(point)
    return out


def _dist2(a: tuple, b: tuple) -> float:
    """Squared Euclidean distance between two 2D points."""
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
