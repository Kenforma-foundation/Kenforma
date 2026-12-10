"""
kenforma.drawing.view.break_crop
================================
Broken views and cropped views — a 2D post-process on projected edges.

A break removes one or more axis-aligned spans from a projected view
and slides the remaining pieces together, leaving a short visual gap
and a pair of break marks. Dimension values stay the model length:
``OrthographicView.to_source_local`` maps a display point back to the
unbroken projection, and ``LinearDimension`` measures that.

A crop clips every projected edge to a closed rectangle or circle.
The clip region keeps that shape; the drawn cut edge is the sheet
standard's short-break line (freehand), or a zigzag when asked.

Gap and mark sizes are sheet millimetres. ``apply_break_crop``
divides them by the view scale so the paper gap stays constant.

Both run on ``HiddenLineData`` after HLR. They do not need OCC. A
view without a break or a crop is byte-identical to the path that
was already on main.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kenforma.drawing.view._hidden_line import (
    HiddenLineData,
    ProjectedCurve,
    ProjectedPolyline,
)


#: Visual gap left after a break, in **sheet** millimetres.
DEFAULT_BREAK_GAP_MM: float = 3.0

#: Zigzag half-width off the break face, sheet mm. Long break.
_ZIGZAG_AMPLITUDE_MM: float = 1.5

#: Distance along the break face between zigzag teeth, sheet mm.
_ZIGZAG_PITCH_MM: float = 3.0

#: Freehand (short-break) wave amplitude, sheet mm.
_FREEHAND_AMPLITUDE_MM: float = 2.0

#: Extra length past the local profile, sheet mm (Y14.2 overrun).
_MARK_OVERRUN_MM: float = 2.0

#: Samples around a cropped circle (clip region only).
_CIRCLE_SAMPLES: int = 64

_EPS: float = 1e-9

#: ``zigzag`` is the long break (thin ruled zigzags, ISO and ANSI).
#: ``freehand`` is the short break (wavy). ``straight`` is an explicit
#: non-default option and is not a standard break line.
_BREAK_STYLES = ('zigzag', 'freehand', 'straight')
_CROP_STYLES = ('freehand', 'zigzag')
_DIRECTIONS = ('x', 'y')
_STYLE_ALIASES = {'s': 'freehand'}


class InvalidBreakError(ValueError):
    """A break that cannot be applied to this view.

    The sentence is for the author. Tests pin the class.
    """

    code: str = 'invalid_break'


class InvalidCropError(ValueError):
    """A crop profile that cannot be applied to this view.

    The sentence is for the author. Tests pin the class.
    """

    code: str = 'invalid_crop'


@dataclass(frozen=True)
class ViewBreak:
    """One removed span along a view-local axis.

    ``start`` / ``end`` are view-local (model) millimetres.
    ``gap`` is sheet millimetres.
    """

    direction: str
    start: float
    end: float
    style: str = 'zigzag'
    gap: float = DEFAULT_BREAK_GAP_MM

    @property
    def removed(self) -> float:
        return self.end - self.start

    @property
    def axis(self) -> int:
        return 0 if self.direction == 'x' else 1


@dataclass(frozen=True)
class ViewCrop:
    """A closed clip profile in view-local millimetres."""

    kind: str
    xmin: float = 0.0
    ymin: float = 0.0
    xmax: float = 0.0
    ymax: float = 0.0
    center: tuple = (0.0, 0.0)
    radius: float = 0.0
    style: str = 'freehand'


def _canonical_style(style, allowed) -> str:
    name = _STYLE_ALIASES.get(style, style)
    if name not in allowed:
        raise InvalidBreakError(
            f"Break style must be 'zigzag', 'freehand', or 'straight', "
            f'got {style!r}.'
        )
    return name


def validate_break(direction, start, end, *, style='zigzag',
                   gap=DEFAULT_BREAK_GAP_MM, existing=()) -> ViewBreak:
    """Build a ``ViewBreak`` or raise ``InvalidBreakError``."""
    if direction not in _DIRECTIONS:
        raise InvalidBreakError(
            f"Break direction must be 'x' or 'y', got {direction!r}."
        )
    try:
        style = _canonical_style(style, _BREAK_STYLES)
    except InvalidBreakError:
        if style not in _BREAK_STYLES and style not in _STYLE_ALIASES:
            raise InvalidBreakError(
                f"Break style must be 'zigzag', 'freehand', or 'straight', "
                f'got {style!r}.'
            )
        raise
    try:
        start_f = float(start)
        end_f = float(end)
        gap_f = float(gap)
    except (TypeError, ValueError) as exc:
        raise InvalidBreakError(
            f'The break ({start!r}, {end!r}) is not a pair of lengths.'
        ) from exc
    if not math.isfinite(start_f) or not math.isfinite(end_f):
        raise InvalidBreakError(
            f'The break ({start_f}, {end_f}) is not a pair of lengths.'
        )
    if end_f <= start_f + _EPS:
        raise InvalidBreakError(
            f'The break ({start_f:.3f}, {end_f:.3f}) has zero width.'
        )
    if not math.isfinite(gap_f) or gap_f <= _EPS:
        raise InvalidBreakError(
            f'The break gap {gap!r} must be a positive length.'
        )
    built = ViewBreak(
        direction=direction, start=start_f, end=end_f,
        style=style, gap=gap_f,
    )
    for other in existing:
        if other.direction != built.direction:
            raise InvalidBreakError(
                f'The break ({built.start:.3f}, {built.end:.3f}) '
                f'is not along the same axis as the break '
                f'({other.start:.3f}, {other.end:.3f}).'
            )
        if built.start < other.end and other.start < built.end:
            raise InvalidBreakError(
                f'The break ({built.start:.3f}, {built.end:.3f}) overlaps '
                f'the break ({other.start:.3f}, {other.end:.3f}).'
            )
    return built


def validate_crop(*, rectangle=None, circle=None, style='freehand') -> ViewCrop:
    """Build a ``ViewCrop`` or raise ``InvalidCropError``."""
    style_name = _STYLE_ALIASES.get(style, style)
    if style_name not in _CROP_STYLES:
        raise InvalidCropError(
            f"Crop style must be 'freehand' or 'zigzag', got {style!r}."
        )
    if rectangle is not None and circle is not None:
        raise InvalidCropError('Pass a rectangle or a circle, not both.')
    if rectangle is None and circle is None:
        raise InvalidCropError('Pass a rectangle or a circle.')
    if rectangle is not None:
        try:
            xmin, ymin, xmax, ymax = (float(v) for v in rectangle)
        except (TypeError, ValueError) as exc:
            raise InvalidCropError(
                f'The crop rectangle {rectangle!r} is not '
                f'(xmin, ymin, xmax, ymax).'
            ) from exc
        if xmax <= xmin + _EPS or ymax <= ymin + _EPS:
            raise InvalidCropError(
                f'The crop rectangle ({xmin:.3f}, {ymin:.3f}, '
                f'{xmax:.3f}, {ymax:.3f}) has zero area.'
            )
        return ViewCrop(
            kind='rectangle', xmin=xmin, ymin=ymin, xmax=xmax, ymax=ymax,
            style=style_name,
        )
    try:
        center, radius = circle
        cx, cy = (float(center[0]), float(center[1]))
        radius_f = float(radius)
    except (TypeError, ValueError, IndexError) as exc:
        raise InvalidCropError(
            f'The crop circle {circle!r} is not ((cx, cy), radius).'
        ) from exc
    if radius_f <= _EPS:
        raise InvalidCropError(
            f'The crop circle at ({cx:.3f}, {cy:.3f}) has zero radius.'
        )
    return ViewCrop(
        kind='circle', center=(cx, cy), radius=radius_f, style=style_name,
    )


def _view_mm(sheet_mm, scale) -> float:
    scale_f = float(scale) if scale else 1.0
    if scale_f <= 1e-9:
        scale_f = 1.0
    return float(sheet_mm) / scale_f


def _local_breaks(breaks, scale) -> tuple:
    """Copy of ``breaks`` whose ``gap`` is view-local millimetres."""
    out = []
    for brk in breaks:
        gap_local = _view_mm(brk.gap, scale)
        if gap_local >= brk.removed - _EPS:
            raise InvalidBreakError(
                f'The break gap {brk.gap:.3f} sheet mm is not smaller '
                f'than the removed span.'
            )
        out.append(ViewBreak(
            direction=brk.direction, start=brk.start, end=brk.end,
            style=brk.style, gap=gap_local,
        ))
    return tuple(out)


def apply_break_crop(data: HiddenLineData, breaks, crop, *,
                     scale=1.0) -> HiddenLineData:
    """Clip and/or break ``data``. Does not mutate the input."""
    breaks = tuple(breaks or ())
    if not breaks and crop is None:
        return data
    local = _local_breaks(breaks, scale) if breaks else ()
    if local:
        _refuse_outside(data, local)
    categories = (
        'visible_sharp', 'visible_smooth', 'visible_outline',
        'hidden_sharp', 'hidden_smooth',
    )
    out = HiddenLineData(
        face_to_occ_face=dict(data.face_to_occ_face),
        edge_endpoints=_transform_edge_endpoints(
            data.edge_endpoints, local, crop),
    )
    for name in categories:
        setattr(
            out, name,
            _transform_polylines(getattr(data, name), local, crop),
        )
    mapped = {}
    for face, lines in data.face_to_polylines.items():
        kept = _transform_polylines(lines, local, crop)
        if kept:
            mapped[face] = kept
    out.face_to_polylines = mapped
    if crop is not None:
        marks = _transform_polylines(_crop_cut_marks(data, crop, scale), local, None)
        if crop.style == 'zigzag':
            out.break_marks.extend(marks)
        else:
            out.crop_outline.extend(marks)
    if local:
        long_m, short_m = _break_marks(data, local, scale)
        out.break_marks.extend(long_m)
        out.break_marks_short.extend(short_m)
    out.recompute_bbox()
    return out


def transform_polylines(polylines, breaks, crop, *, scale=1.0,
                        cut_marks=None) -> list:
    """Public clip/break of a list of polylines (section hatch).

    ``cut_marks`` is the exact freehand / zigzag polylines already
    drawn (``crop_outline``, ``break_marks``, ``break_marks_short``).
    ``SectionView`` always passes the live marks. When ``cut_marks``
    is None the fallback rebuilds them from ``polylines``' own bbox,
    so a short face can get a different wave phase than the sheet
    (the B1 mismatch). Pass the live marks whenever the caller has
    them.
    """
    local = _local_breaks(breaks, scale) if breaks else ()
    out = _transform_polylines(polylines, local, crop)
    if cut_marks is None:
        src = HiddenLineData(
            visible_sharp=[list(p) for p in polylines if p])
        src.recompute_bbox()
        cut_marks = _drawn_cut_marks(src, local, crop, scale)
    if not cut_marks:
        return out
    conformed = []
    for poly in out:
        pts = _conform_ring_to_cut_style(
            list(poly), local, crop, scale, cut_marks)
        if len(pts) < 2:
            conformed.append(poly)
        else:
            conformed.append(ProjectedPolyline(
                pts, curve=getattr(poly, 'curve', None)))
    return conformed


def _parse_region_shape(item):
    """Outer ring and holes for one hatch-region item, or ``(None, [])``.

    The same list/tuple shapes ``transform_regions`` already accepted:
    a raw outer ring, ``(outer, [hole, ...])``, or ``(outer, [])``.
    Anything else is skipped. Ambiguous two-element values keep their
    legacy interpretation; this is not an input-validation gate.
    """
    if not (
        isinstance(item, (list, tuple))
        and item
        and isinstance(item[0], (list, tuple))
    ):
        return None, []
    if len(item) == 2 and item[1] and isinstance(item[1][0], (list, tuple)):
        return item[0], item[1]
    if len(item) == 2 and item[1] == []:
        return item[0], []
    return item, []


def transform_regions(regions, breaks, crop, *, scale=1.0,
                      cut_marks=None) -> list:
    """Clip/break filled hatch regions so nothing fills a removed span.

    The conform step never invents a region from an empty clip (so a
    crop inside a hole still returns ``[]``) and never drops a
    surviving region.

    ``cut_marks`` is the exact freehand / zigzag polylines already
    drawn. ``SectionView`` always passes them. When ``cut_marks`` is
    None the fallback rebuilds marks from the regions' own outers, so
    a short face can get a different wave phase than the sheet (the
    B1 mismatch). Pass the live marks whenever the caller has them.
    """
    local = _local_breaks(breaks, scale) if breaks else ()
    parsed = []
    for item in regions or ():
        outer, holes = _parse_region_shape(item)
        if outer is None:
            continue
        parsed.append((list(outer), [list(h) for h in holes]))
    if not parsed:
        return []
    if cut_marks is None:
        src = HiddenLineData(visible_sharp=[list(outer) for outer, _ in parsed])
        src.recompute_bbox()
        cut_marks = _drawn_cut_marks(src, local, crop, scale)
    out = []
    for outer, holes in parsed:
        out.extend(_split_region(
            outer, holes, local, crop, scale, cut_marks))
    return out


def _split_region(outer, holes, breaks, crop, scale=1.0, cut_marks=None) -> list:
    regions = [(list(outer), [list(h) for h in holes])]
    if crop is not None:
        clipped = []
        for outer_pts, hole_pts in regions:
            kept = _clip_region_crop(outer_pts, hole_pts, crop)
            if kept is not None:
                clipped.append(kept)
        regions = clipped
    if breaks:
        split = []
        for outer_pts, hole_pts in regions:
            split.extend(_split_region_breaks(outer_pts, hole_pts, breaks))
        regions = split
    result = []
    for outer_pts, hole_pts in regions:
        if len(outer_pts) < 3:
            continue
        if breaks:
            outer_pts = [display_point(pt, breaks) for pt in outer_pts]
            hole_pts = [[display_point(pt, breaks) for pt in hole] for hole in hole_pts]
        # Exact crop/break clip is a ruled cut. The drawn freehand
        # / zigzag outline wobbles, so hatch sitting on that ruled
        # cut pokes past the outline (QA1 F2). Conform uses the same
        # mark polylines the sheet draws (B1).
        new_outer, new_holes = _conform_region_to_cut_style(
            outer_pts, hole_pts, breaks, crop, scale, cut_marks)
        if len(_open_ring(new_outer)) < 3:
            result.append((outer_pts, hole_pts))
        else:
            result.append((new_outer, new_holes))
    return result


def _styled_cut_style(style) -> bool:
    return style in ('freehand', 'zigzag')


def _on_cut_tol(scale, sheet_mm=0.6) -> float:
    """'On the cut' snap, constant in sheet millimetres (S1)."""
    return _view_mm(sheet_mm, scale)


def _open_ring(points) -> list:
    pts = list(points)
    if len(pts) >= 2 and _same_point(pts[0], pts[-1]):
        pts = pts[:-1]
    return pts


def _same_open_ring(a, b) -> bool:
    """True when open rings are the same cycle (rotation and winding)."""
    oa, ob = _open_ring(a), _open_ring(b)
    if len(oa) != len(ob):
        return False
    if not oa:
        return True
    n = len(oa)
    for seq in (ob, list(reversed(ob))):
        for i in range(n):
            if all(
                    _same_point(oa[k], seq[(i + k) % n])
                    for k in range(n)
            ):
                return True
    return False


def _drawn_cut_marks(source: HiddenLineData, breaks, crop, scale) -> list:
    """The exact polylines ``_crop_cut_marks`` / ``_break_marks`` draw."""
    marks = []
    if crop is not None and _styled_cut_style(crop.style):
        raw = _crop_cut_marks(source, crop, scale)
        if breaks:
            raw = _transform_polylines(raw, breaks, None)
        marks.extend(list(p) for p in raw)
    if breaks:
        long_m, short_m = _break_marks(source, breaks, scale)
        marks.extend(list(p) for p in long_m)
        marks.extend(list(p) for p in short_m)
    return marks


def _style_circle_loop(center, radius, style, scale):
    """Exact 64-gon and the matching freehand/zigzag loop.

    Fallback when no drawn marks were passed in. Marks themselves
    still style each run separately so run ends stay on the circle.
    """
    samples = _circle_polygon(center, radius)
    if style == 'zigzag':
        styled = _zigzag_along(samples, scale)
    elif style == 'freehand':
        styled = _freehand_along(samples, scale)
    else:
        styled = list(samples)
    return samples, styled


def _circle_mark_samples(cut_marks, crop, scale):
    """Exact/styled sample pairs taken from the drawn crop marks."""
    amp = _view_mm(
        _ZIGZAG_AMPLITUDE_MM if crop.style == 'zigzag'
        else _FREEHAND_AMPLITUDE_MM,
        scale)
    tol = _on_cut_tol(scale, 0.75) + amp
    cx, cy = crop.center
    radius = crop.radius
    samples, styled = [], []
    for mark in cut_marks or ():
        pts = list(mark)
        if len(pts) < 2:
            continue
        near = sum(
            1 for p in pts
            if abs(math.hypot(p[0] - cx, p[1] - cy) - radius) <= tol
        )
        if near < max(2, len(pts) // 2):
            continue
        for p in pts:
            ang = math.atan2(p[1] - cy, p[0] - cx)
            samples.append((cx + radius * math.cos(ang),
                            cy + radius * math.sin(ang)))
            styled.append(p)
    if not styled:
        return _style_circle_loop(crop.center, crop.radius, crop.style, scale)
    return samples, styled


def _on_crop_circle(point, crop, scale) -> bool:
    if crop is None or crop.kind != 'circle':
        return False
    cx, cy = crop.center
    return abs(
        math.hypot(point[0] - cx, point[1] - cy) - crop.radius
    ) <= _on_cut_tol(scale, 0.75)


def _segment_intersection(p1, p2, q1, q2):
    """Inclusive intersection of two finite segments, or ``None``.

    Parallel / collinear overlap is not a single hit. A touch at an
    endpoint is returned so a wave that meets a part edge at the
    original junction still pins that junction.
    """
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    x3, y3 = float(q1[0]), float(q1[1])
    x4, y4 = float(q2[0]), float(q2[1])
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) <= 1e-18:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    u = ((x1 - x3) * (y1 - y2) - (y1 - y3) * (x1 - x2)) / den
    # Inclusive endpoint: ``_EPS`` (1e-9) is this module's geometric
    # floor (the same bound clip/quant tests use), not a sheet-mm
    # budget and not scale-dependent. A wave that meets the part
    # edge at a vertex still pins that junction.
    if t < -_EPS or t > 1.0 + _EPS or u < -_EPS or u > 1.0 + _EPS:
        return None
    t = max(0.0, min(1.0, t))
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))


def _segment_line_intersection(p1, p2, q1, q2):
    """Inclusive intersection of segment ``p1``→``p2`` with the infinite
    line through ``q1``→``q2``, or ``None``.

    ``t`` is bounded to the wave segment; ``u`` is free so this is a
    true line query and does not invent a 1e6-long finite stand-in.
    Parallel / collinear overlap is not a single hit. Parameter slack
    is ``_EPS``, same as ``_segment_intersection``.
    """
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    x3, y3 = float(q1[0]), float(q1[1])
    x4, y4 = float(q2[0]), float(q2[1])
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) <= 1e-18:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    if t < -_EPS or t > 1.0 + _EPS:
        return None
    t = max(0.0, min(1.0, t))
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))


def _mark_runs(cut_marks, styled) -> list:
    """Open polylines the drawn wave is sampled on.

    Each crop mark is its own run so a concatenated sample list
    cannot invent a chord from the end of one run to the start of
    the next. No marks: treat ``styled`` as one open polyline.
    """
    runs = []
    for mark in cut_marks or ():
        pts = list(mark)
        if len(pts) >= 2:
            runs.append(pts)
    if not runs:
        pts = list(styled)
        if len(pts) >= 2:
            runs = [pts]
    return runs


def _edge_param(point, a, b) -> float:
    """Scalar position of ``point`` along ``a``→``b`` (unbounded)."""
    dx = float(b[0]) - float(a[0])
    dy = float(b[1]) - float(a[1])
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return 0.0
    return (
        (float(point[0]) - float(a[0])) * dx
        + (float(point[1]) - float(a[1])) * dy
    ) / span


def _snap_hit_to_edge(hit, a, b):
    """Project a wave/edge hit onto the authored part-edge axis."""
    if abs(float(a[0]) - float(b[0])) <= _EPS:
        return (float(a[0]), float(hit[1]))
    if abs(float(a[1]) - float(b[1])) <= _EPS:
        return (float(hit[0]), float(a[1]))
    return (float(hit[0]), float(hit[1]))


def _canonical_edge_key(a, b):
    pa = (round(float(a[0]), 9), round(float(a[1]), 9))
    pb = (round(float(b[0]), 9), round(float(b[1]), 9))
    return (pa, pb) if pa <= pb else (pb, pa)


def _marks_intersections_on_edge(cut_marks, styled, a, b, *, line=False):
    """All unique drawn-wave ∩ part-edge hits, in ``a``→``b`` order.

    ``line=True`` uses the infinite line through ``a``→``b``. Hits
    that share an endpoint of two adjacent wave segments are kept
    once so a single crossing does not look like two.
    """
    hit_fn = _segment_line_intersection if line else _segment_intersection
    found = []
    for pts in _mark_runs(cut_marks, styled):
        for p, q in zip(pts, pts[1:]):
            hit = hit_fn(p, q, a, b)
            if hit is None:
                continue
            hit = _snap_hit_to_edge(hit, a, b)
            t = _edge_param(hit, a, b)
            if any(
                abs(t - t0) <= _EPS
                or math.hypot(hit[0] - h0[0], hit[1] - h0[1]) <= _EPS
                for t0, h0 in found
            ):
                continue
            found.append((t, hit))
    found.sort(key=lambda item: item[0])
    return [hit for _t, hit in found]


def _marks_intersect_segment(cut_marks, styled, a, b, near=None,
                            line=False):
    """Drawn-wave ∩ part-edge ``a``→``b``, the hit closest to ``near``.

    ``near`` defaults to ``a``. ``line=True`` intersects the infinite
    line through ``a``→``b`` so an outward overshoot past the original
    clip segment is still visible.
    """
    target = a if near is None else near
    hits = _marks_intersections_on_edge(
        cut_marks, styled, a, b, line=line)
    if not hits:
        return None
    return min(
        hits,
        key=lambda hit: math.hypot(hit[0] - target[0], hit[1] - target[1]),
    )


def _part_edge_at(point, ring, crop, scale):
    """Part-edge incident to a circle/part junction, or ``None``.

    A clip-arc edge has both ends and its midpoint on the crop
    circle. The other incident edge is the original part edge; the
    junction must stay on that edge rather than being pulled along
    a radius.
    """
    opened = _open_ring(ring)
    n = len(opened)
    if n < 2:
        return None
    idx = None
    for i, p in enumerate(opened):
        if _same_point(p, point):
            idx = i
            break
    if idx is None:
        return None
    prev = opened[idx - 1]
    nxt = opened[(idx + 1) % n]
    prev_circ = _circular_clip_edge(prev, point, crop, scale)
    next_circ = _circular_clip_edge(point, nxt, crop, scale)
    if prev_circ and not next_circ:
        return (point, nxt)
    if next_circ and not prev_circ:
        return (prev, point)
    if not prev_circ and not next_circ:
        if (math.hypot(nxt[0] - point[0], nxt[1] - point[1])
                >= math.hypot(point[0] - prev[0], point[1] - prev[1])):
            return (point, nxt)
        return (prev, point)
    return None


def _circular_clip_edge(a, b, crop, scale) -> bool:
    """True when ``a``→``b`` is a clip-arc chord, not a part edge."""
    if not (_on_crop_circle(a, crop, scale)
            and _on_crop_circle(b, crop, scale)):
        return False
    return _on_crop_circle(_lerp(a, b, 0.5), crop, scale)


def _junction_span_has_samples(point, ring, crop, scale, samples, styled,
                               original) -> bool:
    """True when an incident part-edge span already carries inward samples."""
    opened = _open_ring(ring)
    n = len(opened)
    if n < 2:
        return False
    idx = None
    for i, p in enumerate(opened):
        if _same_point(p, point):
            idx = i
            break
    if idx is None:
        return False
    for neighbor in (opened[idx - 1], opened[(idx + 1) % n]):
        if _circular_clip_edge(point, neighbor, crop, scale):
            continue
        if not (_on_crop_circle(point, crop, scale)
                and _on_crop_circle(neighbor, crop, scale)):
            continue
        if _inward_styled_on_arc(
                point, neighbor, crop, samples, styled, original):
            return True
        if _inward_styled_on_arc(
                neighbor, point, crop, samples, styled, original):
            return True
    return False


def _pair_hits_along_edge(junc_indices, opened, hits, a, b) -> dict:
    """One-to-one junction→hit map walking ``a``→``b``.

    Equal counts zip in boundary order (B2: two y=20 hits near
    x≈99.9 both used to go to the left endpoint). Extra hits keep
    the first and last so the two ends of the span still map to
    the two extreme crossings. Fewer hits than junctions: each
    hit takes the nearest unused junction, so a single inward
    crossing still relocates only its nearer clip vertex.
    """
    if not junc_indices or not hits:
        return {}
    juncs = sorted(
        junc_indices,
        key=lambda i: _edge_param(opened[i], a, b),
    )
    ordered = sorted(hits, key=lambda h: _edge_param(h, a, b))
    n_j, n_h = len(juncs), len(ordered)
    out = {}
    if n_h >= n_j:
        if n_j == 1:
            target = opened[juncs[0]]
            out[juncs[0]] = min(
                ordered,
                key=lambda h: math.hypot(
                    h[0] - target[0], h[1] - target[1]),
            )
            return out
        for k, ji in enumerate(juncs):
            hi = int(round(k * (n_h - 1) / (n_j - 1)))
            out[ji] = ordered[hi]
        return out
    remaining = list(juncs)
    for hit in ordered:
        best = min(
            remaining,
            key=lambda ji: math.hypot(
                hit[0] - opened[ji][0], hit[1] - opened[ji][1]),
        )
        out[best] = hit
        remaining.remove(best)
    return out


def _unresolved_part_edge_junction(
        point, edge, ring, crop, scale, samples, styled, original,
        cut_marks):
    """Drop vs keep a junction that received no finite-edge hit.

    Drop only when the wave never meets this part-edge *line*
    (scale 0.5 top stays below y=20) and inward samples already
    replace the span. An outward crossing past the original
    segment must keep the clip vertex.
    """
    if _junction_span_has_samples(
            point, ring, crop, scale, samples, styled, original):
        if _marks_intersect_segment(
                cut_marks, styled, edge[0], edge[1], near=point,
                line=True) is None:
            return None
    return point


def _assign_part_edge_junctions(
        opened, crop, scale, cut_marks, styled, original, samples) -> dict:
    """Map ring index → relocated hit or ``None`` (drop).

    Part-edge junctions on one clip chord share the wave/edge
    crossings of that chord. Pairing is in boundary order along
    the edge, not nearest original endpoint (B2).
    """
    groups = {}
    for i, p in enumerate(opened):
        if not _on_crop_circle(p, crop, scale):
            continue
        edge = _part_edge_at(p, opened, crop, scale)
        if edge is None:
            continue
        key = _canonical_edge_key(edge[0], edge[1])
        rec = groups.setdefault(key, {'edge': edge, 'idxs': []})
        rec['idxs'].append(i)
    assigned = {}
    for rec in groups.values():
        edge_a, edge_b = rec['edge']
        hits = _marks_intersections_on_edge(
            cut_marks, styled, edge_a, edge_b)
        paired = _pair_hits_along_edge(
            rec['idxs'], opened, hits, edge_a, edge_b)
        for i in rec['idxs']:
            point = opened[i]
            if i in paired:
                hit = _snap_hit_to_edge(paired[i], edge_a, edge_b)
                if original is None or _point_on_or_in_ring(
                        original, hit, from_point=point):
                    assigned[i] = hit
                else:
                    assigned[i] = point
                continue
            assigned[i] = _unresolved_part_edge_junction(
                point, rec['edge'], opened, crop, scale,
                samples, styled, original, cut_marks)
    return assigned


def _pull_circle_vertex(point, crop, samples, styled, scale, original=None,
                       ring=None, cut_marks=None):
    """Place a clip-circle vertex on the live polyline.

    ``_freehand_along`` offsets along the chord normal, so the wave
    shifts radius *and* polar angle. Applying the nearest sample's
    radius at the original vertex angle sat the region off the drawn
    polyline. Snap to the styled sample itself (the min(exact, waved)
    envelope). Part-edge junctions are assigned in
    ``_assign_part_edge_junctions`` (boundary order along the edge)
    before this helper runs; a leftover junction here only drops or
    keeps the original clip vertex.

    Returns ``None`` to drop a junction whose incident part-edge span
    already has inward samples (scale 0.5 top: the wave never reaches
    y=20, so keeping the original clip vertex spikes an ear that hatch
    then crosses).
    """
    if not _on_crop_circle(point, crop, scale):
        return point
    if ring is not None:
        edge = _part_edge_at(point, ring, crop, scale)
        if edge is not None:
            return _unresolved_part_edge_junction(
                point, edge, ring, crop, scale, samples, styled,
                original, cut_marks)
    if not samples or not styled:
        return point
    ia = _sample_index(point, crop, samples)
    waved = styled[ia]
    cx, cy = crop.center
    rs = math.hypot(waved[0] - cx, waved[1] - cy)
    if rs < crop.radius - _EPS:
        if original is None or _point_on_or_in_ring(
                original, waved, from_point=point):
            return waved
    return point


def _sample_index(point, crop, samples) -> int:
    cx, cy = crop.center
    ang = math.atan2(point[1] - cy, point[0] - cx) % (2.0 * math.pi)
    best_i, best_d = 0, 1e9
    for i, p in enumerate(samples):
        a = math.atan2(p[1] - cy, p[0] - cx) % (2.0 * math.pi)
        d = abs((a - ang + math.pi) % (2.0 * math.pi) - math.pi)
        if d < best_d:
            best_i, best_d = i, d
    return best_i


def _inward_styled_on_arc(a, b, crop, samples, styled, original) -> list:
    """Inward envelope samples on the polar arc ``a``→``b``.

    Walks ``a``→``b`` in the ring's own direction (N1): the cross
    product of centre→``a`` and ``a``→``b`` picks CCW vs CW, so a
    clockwise outer does not take the complementary arc.

    Samples are selected by polar angle, not concatenated-run index.
    Index walking jumped the pad-gap (N3) and, between part-edge
    junctions, would splice the long way around both runs. Styled
    points outside the original ring (overshoot, pad-gap) are
    skipped so a wave taller than the face cannot bow-tie (S3).
    """
    if len(samples) < 2:
        return []
    cx, cy = crop.center
    ang_a = math.atan2(a[1] - cy, a[0] - cx)
    ang_b = math.atan2(b[1] - cy, b[0] - cx)
    cross = ((a[0] - cx) * (b[1] - cy) - (a[1] - cy) * (b[0] - cx))
    ccw = cross >= 0.0
    sweep = (ang_b - ang_a) % (2.0 * math.pi)
    if not ccw:
        sweep = (ang_a - ang_b) % (2.0 * math.pi)
    if sweep <= _EPS or sweep >= 2.0 * math.pi - _EPS:
        return []
    picked = []
    for exact, waved in zip(samples, styled):
        rs = math.hypot(waved[0] - cx, waved[1] - cy)
        pt = waved if rs < crop.radius - _EPS else exact
        # Polar of the point that lands on the ring, from the
        # (possibly relocated) span ends. Exact-sample angle
        # kept points whose wave had already shifted past the
        # new junction, which is the B1 backtracking ear.
        ang = math.atan2(pt[1] - cy, pt[0] - cx)
        t = ((ang - ang_a) % (2.0 * math.pi) if ccw
             else (ang_a - ang) % (2.0 * math.pi))
        if t <= _EPS or t >= sweep - _EPS:
            continue
        if original is None or _point_on_or_in_ring(
                original, pt, from_point=a):
            picked.append((t, pt))
    picked.sort(key=lambda item: item[0])
    return [pt for _t, pt in picked]


def _outer_is_crop_disk(outer, crop, scale) -> bool:
    """True only for the full crop disk, not a part ∩ circle.

    A bar clipped to the circle can have every vertex on the circle
    (the part edges only contribute the intersection points). Those
    rings must not be replaced by the full inward loop.

    Clipper vertices in the ring are not enough: a concave notch
    between the 64-gon samples still leaves material (item 16). The
    clipper is that gon, so the continuous disk it actually covers
    is the inscribed circle; a notch closer than that is not the
    crop disk.
    """
    if crop is None or crop.kind != 'circle':
        return False
    pts = _open_ring(outer)
    if len(pts) < 8:
        return False
    if not _ring_contains(pts, crop.center):
        return False
    tol = _on_cut_tol(scale, 0.75)
    for p in _circle_polygon(crop.center, crop.radius):
        if _ring_contains(pts, p):
            continue
        if any(math.hypot(p[0] - q[0], p[1] - q[1]) <= tol for q in pts):
            continue
        return False
    inscribed = crop.radius * math.cos(math.pi / _CIRCLE_SAMPLES)
    return _ring_contains_disk(pts, crop.center, inscribed)


def _inward_circle_loop(samples, styled, crop) -> list:
    cx, cy = crop.center
    out = []
    for exact, waved in zip(samples, styled):
        rs = math.hypot(waved[0] - cx, waved[1] - cy)
        out.append(waved if rs < crop.radius - _EPS else exact)
    if out and not _same_point(out[0], out[-1]):
        out.append(out[0])
    return out


def _mark_station_at(mark, coord, along_axis, station_axis):
    """Station-axis coordinate of ``mark`` at ``coord`` along the face."""
    for a, b in zip(mark, mark[1:]):
        a_c, b_c = float(a[along_axis]), float(b[along_axis])
        lo, hi = (a_c, b_c) if a_c <= b_c else (b_c, a_c)
        if coord < lo - 1e-6 or coord > hi + 1e-6:
            continue
        if abs(b_c - a_c) <= _EPS:
            return 0.5 * (float(a[station_axis]) + float(b[station_axis]))
        t = (coord - a_c) / (b_c - a_c)
        return float(a[station_axis]) + t * (
            float(b[station_axis]) - float(a[station_axis]))
    return None


def _station_mark(cut_marks, station, axis, scale):
    """The drawn mark whose ends sit on ``station`` (same lo/hi as the sheet)."""
    tol = _on_cut_tol(scale)
    for mark in cut_marks or ():
        pts = list(mark)
        if len(pts) < 2:
            continue
        if (abs(float(pts[0][axis]) - station) <= tol
                and abs(float(pts[-1][axis]) - station) <= tol):
            return pts
    return None


def _pull_to_station(point, station, axis, mark, scale, *, interior,
                    original=None):
    """Move a vertex on a styled cut face back onto the drawn wave.

    ``interior`` is +1 when the kept material is on the +axis side of
    ``station`` (right of a vertical cut, above a horizontal cut).
    A pull that would pass the first interior crossing of
    ``original`` is skipped so a wave taller than the face cannot
    bow-tie or jump a U-slot (S3). When the wave exceeds that
    width the vertex stays on the ruled station — hatch then
    covers a sliver the drawn wave marks as removed (thin-web
    limitation, S2).
    """
    tol = _on_cut_tol(scale)
    if mark is None or abs(float(point[axis]) - station) > tol:
        return point
    along = 1 - axis
    waved = _mark_station_at(mark, float(point[along]), along, axis)
    if waved is None:
        return point
    if original is not None:
        limit = _ring_extent_at(
            original, axis, float(point[along]), interior,
            station=station)
        if interior > 0 and waved >= limit - _EPS:
            return point
        if interior < 0 and waved <= limit + _EPS:
            return point
    coord = float(point[axis])
    if interior > 0 and waved > coord + _EPS:
        return ((waved, point[1]) if axis == 0 else (point[0], waved))
    if interior < 0 and waved < coord - _EPS:
        return ((waved, point[1]) if axis == 0 else (point[0], waved))
    return point


def _inward_mark_samples(a, b, station, axis, mark, scale, *, interior,
                        original=None):
    """Wave samples between ``a`` and ``b`` that sit inside the kept piece."""
    tol = _on_cut_tol(scale)
    if mark is None:
        return []
    if (abs(float(a[axis]) - station) > tol
            or abs(float(b[axis]) - station) > tol):
        return []
    along = 1 - axis
    a_c, b_c = float(a[along]), float(b[along])
    lo, hi = (a_c, b_c) if a_c <= b_c else (b_c, a_c)
    inserted = []
    for p in mark:
        c = float(p[along])
        if c <= lo + _EPS or c >= hi - _EPS:
            continue
        coord = float(p[axis])
        if original is not None:
            limit = _ring_extent_at(
                original, axis, c, interior, station=station)
            if interior > 0 and coord >= limit - _EPS:
                continue
            if interior < 0 and coord <= limit + _EPS:
                continue
        if interior > 0 and coord > station + _EPS:
            inserted.append(p)
        elif interior < 0 and coord < station - _EPS:
            inserted.append(p)
    inserted.sort(key=lambda p: float(p[along]), reverse=b_c < a_c)
    return inserted


def _conform_ring_to_station(pts, station, axis, cut_marks, scale, *, interior,
                            original=None):
    mark = _station_mark(cut_marks, station, axis, scale)
    if mark is None:
        return pts
    opened = _open_ring(pts)
    out = []
    for a, b in zip(opened, opened[1:] + opened[:1]):
        out.append(_pull_to_station(
            a, station, axis, mark, scale, interior=interior,
            original=original))
        out.extend(_inward_mark_samples(
            a, b, station, axis, mark, scale, interior=interior,
            original=original))
    if out and not _same_point(out[0], out[-1]):
        out.append(out[0])
    return out


def _dedup_ring(pts) -> list:
    """Drop consecutive duplicates, including a repeated close."""
    out = []
    for p in pts:
        if not out or not _same_point(out[-1], p):
            out.append(p)
    if len(out) >= 2 and _same_point(out[0], out[-1]):
        out.pop()
    return out


def _live_wave_loop(cut_marks, crop, scale):
    """Closed polyline of the drawn circular crop wave.

    One mark run is the live outline; the last-to-first chord is the
    same closing edge the sheet draws. Several runs fall back to the
    full styled loop so inside / outside stays defined across a
    pad-gap.
    """
    samples, styled = _circle_mark_samples(cut_marks, crop, scale)
    runs = _mark_runs(cut_marks, styled)
    loop = None
    if len(runs) == 1 and len(runs[0]) >= 3:
        loop = list(runs[0])
    elif styled and len(styled) >= 3:
        loop = list(styled)
    if loop is None:
        return samples, styled, []
    if not _same_point(loop[0], loop[-1]):
        loop.append(loop[0])
    return samples, styled, loop


def _wave_hits_on_edge(wave_loop, a, b) -> list:
    """Wave ∩ ``a``→``b`` hits, in ``a``→``b`` order."""
    pts = _open_ring(wave_loop)
    found = []
    for p, q in zip(pts, pts[1:] + pts[:1]):
        hit = _segment_intersection(p, q, a, b)
        if hit is None:
            continue
        t = _edge_param(hit, a, b)
        if t < -_EPS or t > 1.0 + _EPS:
            continue
        if any(
            abs(t - t0) <= _EPS
            or math.hypot(hit[0] - h0[0], hit[1] - h0[1]) <= _EPS
            for t0, h0 in found
        ):
            continue
        found.append((t, hit))
    found.sort(key=lambda item: item[0])
    return [hit for _t, hit in found]


def _ring_properly_crosses_wave(ring, wave_loop) -> bool:
    opened = _open_ring(ring)
    wo = _open_ring(wave_loop)
    if len(opened) < 2 or len(wo) < 2:
        return False
    for a, b in zip(opened, opened[1:] + opened[:1]):
        for w1, w2 in zip(wo, wo[1:] + wo[:1]):
            if _open_segments_cross(a, b, w1, w2):
                return True
    return False


def _ring_has_span_outside_wave(ring, wave_loop) -> bool:
    """True when a chord midpoint sits strictly outside the live wave.

    A tessellated part chord can rest both endpoints on the wave
    and still cut the exterior of an inward lobe. That chord does
    not properly cross, but hatch generated to it does.
    """
    opened = _open_ring(ring)
    if len(opened) < 2 or len(_open_ring(wave_loop)) < 3:
        return False
    for a, b in zip(opened, opened[1:] + opened[:1]):
        mid = _lerp(a, b, 0.5)
        if not _point_on_or_in_ring(wave_loop, mid):
            return True
    return False


def _clip_ring_to_live_wave(ring, crop, scale, cut_marks, original=None) -> list:
    """Clip tessellated part edges to the live freehand / zigzag wave.

    Circle crop clips against the 64-gon, then splices the wave onto
    clip-arc edges. A 32-gon hole or capsule-cap chord still inside
    that gon can properly cross an inward wave lobe. Split each
    chord at every ordered live-polyline hit and classify each
    sub-interval by its own midpoint so an off-centre outside run is
    not missed. Follow the wave between exit and re-entry so the
    region stays on the interior side of the drawn outline.
    Open polylines are unchanged. A closed ring that neither
    properly crosses nor has a chord midpoint outside the wave is
    unchanged.
    """
    if crop is None or crop.kind != 'circle':
        return ring
    opened = _open_ring(ring)
    if len(opened) < 3:
        return ring
    if not (len(ring) >= 2 and _same_point(ring[0], ring[-1])):
        return ring
    samples, styled, wave = _live_wave_loop(cut_marks, crop, scale)
    if len(_open_ring(wave)) < 3:
        return ring
    if not (
            _ring_properly_crosses_wave(ring, wave)
            or _ring_has_span_outside_wave(ring, wave)
    ):
        return ring

    flipped = _ring_signed_area(opened) < 0.0
    if flipped:
        opened = list(reversed(opened))

    def inside(point) -> bool:
        return _point_on_or_in_ring(wave, point)

    start = None
    for i, point in enumerate(opened):
        if inside(point):
            start = i
            break
    if start is None:
        return ring

    n = len(opened)
    out = []
    pending_exit = None

    def emit(point) -> None:
        if not out or not _same_point(out[-1], point):
            out.append(point)

    for k in range(n):
        i = (start + k) % n
        a = opened[i]
        b = opened[(i + 1) % n]
        cuts = [(0.0, a)]
        for hit in _wave_hits_on_edge(wave, a, b):
            t = _quant(max(0.0, min(1.0, _edge_param(hit, a, b))))
            if t <= _EPS or t >= 1.0 - _EPS:
                continue
            if any(abs(t - t0) <= _EPS for t0, _ in cuts):
                continue
            cuts.append((t, hit))
        cuts.append((1.0, b))
        if k == 0:
            emit(a)
        for (t0, p0), (t1, p1) in zip(cuts, cuts[1:]):
            if t1 - t0 <= _EPS:
                continue
            mid = _lerp(a, b, 0.5 * (t0 + t1))
            if inside(mid):
                if pending_exit is not None:
                    out.extend(_inward_styled_on_arc(
                        pending_exit, p0, crop, samples, styled,
                        original))
                    emit(p0)
                    pending_exit = None
                emit(p1)
            elif pending_exit is None:
                emit(p0)
                pending_exit = p0

    # The walk starts at an inside vertex. An outside run that wraps
    # through that start is classified at the end of the loop with
    # pending_exit still set — flush the inward wave onto the close
    # so a 2-run crop (pad-gap on the part edge) does not keep a
    # stale chord from the last exit to the start.
    if pending_exit is not None and out:
        out.extend(_inward_styled_on_arc(
            pending_exit, out[0], crop, samples, styled, original))

    out = _dedup_ring(out)
    if len(out) < 3:
        return ring
    if flipped:
        out = list(reversed(out))
    if not _same_point(out[0], out[-1]):
        out.append(out[0])
    return out


def _conform_ring_to_circle(outer, crop, scale, cut_marks, original=None) -> list:
    samples, styled = _circle_mark_samples(cut_marks, crop, scale)
    if _outer_is_crop_disk(outer, crop, scale):
        return _clip_ring_to_live_wave(
            _inward_circle_loop(samples, styled, crop),
            crop, scale, cut_marks, original)
    # Completeness first: clip the tessellated part∩circle (the
    # 64-gon clip, including unresolved part-edge chords) to the
    # live wave. Dropping a junction that received no finite-edge
    # hit and polar-splicing from that stale clip vertex underfills
    # a wedge — scale 0.5 top stays below y=20, so there is still
    # no top-edge intersection, but the 64-gon edges that *do*
    # meet the wave are the closed boundary of material ∩ envelope.
    waved = _clip_ring_to_live_wave(
        outer, crop, scale, cut_marks, original)
    if (
            len(_open_ring(waved)) >= 3
            and not _same_open_ring(waved, outer)
    ):
        return waved
    opened = _open_ring(outer)
    # Snap/drop first, then splice using the *relocated* endpoints.
    # Selecting samples from the original junctions left points that
    # now sit past the moved vertex, so the ring backtracked into an
    # ear and non-adjacent edges crossed (B1). Part-edge junctions
    # share one clip chord: pair each with a wave/edge hit in
    # boundary order along that chord (B2), not by nearest original
    # endpoint.
    assigned = _assign_part_edge_junctions(
        opened, crop, scale, cut_marks, styled, original, samples)
    snapped = []
    for i, p in enumerate(opened):
        if i in assigned:
            snapped.append(assigned[i])
        else:
            snapped.append(_pull_circle_vertex(
                p, crop, samples, styled, scale, original,
                ring=opened, cut_marks=cut_marks))

    out = []
    n = len(opened)
    for i in range(n):
        a = opened[i]
        b = opened[(i + 1) % n]
        sa = snapped[i]
        sb = snapped[(i + 1) % n]
        if sa is not None:
            out.append(sa)
        if not (_on_crop_circle(a, crop, scale)
                and _on_crop_circle(b, crop, scale)):
            continue
        a_sel = a if sa is None else sa
        b_sel = b if sb is None else sb
        out.extend(_inward_styled_on_arc(
            a_sel, b_sel, crop, samples, styled, original))
    out = _dedup_ring(out)
    if out and not _same_point(out[0], out[-1]):
        out.append(out[0])
    return _clip_ring_to_live_wave(out, crop, scale, cut_marks, original)


def _usable_original_ring(pts) -> bool:
    """True for a closed filled ring; open cut-face polylines are not."""
    opened = _open_ring(pts)
    if len(opened) < 3 or len(pts) < 2:
        return False
    if not _same_point(pts[0], pts[-1]):
        return False
    return abs(_ring_signed_area(opened)) > 1e-8


def _conform_ring_to_cut_style(ring, breaks, crop, scale, cut_marks) -> list:
    original = list(ring) if _usable_original_ring(ring) else None
    pts = list(ring)
    if crop is not None and _styled_cut_style(crop.style):
        if crop.kind == 'circle':
            pts = _conform_ring_to_circle(
                pts, crop, scale, cut_marks, original)
        elif crop.kind == 'rectangle':
            pts = _conform_ring_to_station(
                pts, crop.xmin, 0, cut_marks, scale, interior=+1,
                original=original)
            pts = _conform_ring_to_station(
                pts, crop.xmax, 0, cut_marks, scale, interior=-1,
                original=original)
            pts = _conform_ring_to_station(
                pts, crop.ymin, 1, cut_marks, scale, interior=+1,
                original=original)
            pts = _conform_ring_to_station(
                pts, crop.ymax, 1, cut_marks, scale, interior=-1,
                original=original)
    if breaks:
        shift = 0.0
        for brk in sorted(breaks, key=lambda item: item.start):
            left = brk.start - shift
            right = left + brk.gap
            if _styled_cut_style(brk.style):
                pts = _conform_ring_to_station(
                    pts, left, brk.axis, cut_marks, scale, interior=-1,
                    original=original)
                pts = _conform_ring_to_station(
                    pts, right, brk.axis, cut_marks, scale, interior=+1,
                    original=original)
            shift += brk.removed - brk.gap
    return pts


def _conform_region_to_cut_style(outer, holes, breaks, crop, scale, cut_marks):
    """Keep hatch on the interior side of the drawn cut outline."""
    new_outer = _conform_ring_to_cut_style(
        outer, breaks, crop, scale, cut_marks)
    new_holes = [
        _conform_ring_to_cut_style(hole, breaks, crop, scale, cut_marks)
        for hole in holes
    ]
    # Re-clip against the original so a leftover overshoot cannot
    # leave the face (S3). A failed clip keeps the original ring
    # rather than dropping the region. Convex SH can then put a
    # tessellated hole/cap chord back across an inward wave lobe;
    # clip those edges to the live polyline.
    new_outer = _keep_conformed_inside_original(new_outer, outer)
    new_holes = [
        _keep_conformed_inside_original(new_hole, hole)
        for new_hole, hole in zip(new_holes, holes)
    ]
    if crop is not None and crop.kind == 'circle' and _styled_cut_style(
            crop.style):
        new_outer = _clip_ring_to_live_wave(
            new_outer, crop, scale, cut_marks, original=outer)
        new_holes = [
            _clip_ring_to_live_wave(
                new_hole, crop, scale, cut_marks, original=hole)
            for new_hole, hole in zip(new_holes, holes)
        ]
    return new_outer, new_holes


def _ring_extent_at(ring, axis, along_coord, interior, station=None) -> float:
    """First interior crossing of ``ring`` on ``axis`` at ``along_coord``.

    Hits at the cut (``station``) are the near edge. The clamp is the
    next crossing in the interior direction, not the far leg of a U
    (S3).
    """
    along = 1 - axis
    hits = []
    pts = _open_ring(ring)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        a_c, b_c = float(a[along]), float(b[along])
        lo, hi = (a_c, b_c) if a_c <= b_c else (b_c, a_c)
        if along_coord < lo - 1e-9 or along_coord > hi + 1e-9:
            continue
        if abs(b_c - a_c) <= _EPS:
            hits.append(0.5 * (float(a[axis]) + float(b[axis])))
        else:
            t = (along_coord - a_c) / (b_c - a_c)
            hits.append(float(a[axis]) + t * (float(b[axis]) - float(a[axis])))
    if not hits:
        coords = [float(p[axis]) for p in pts] or [0.0]
        return max(coords) if interior > 0 else min(coords)
    if station is None:
        return max(hits) if interior > 0 else min(hits)
    inward = []
    for hit in hits:
        if interior > 0 and hit > station + 1e-9:
            inward.append(hit)
        elif interior < 0 and hit < station - 1e-9:
            inward.append(hit)
    if not inward:
        return station
    return min(inward) if interior > 0 else max(inward)


def _ring_signed_area(pts) -> float:
    opened = _open_ring(pts)
    area = 0.0
    n = len(opened)
    for i in range(n):
        a, b = opened[i], opened[(i + 1) % n]
        area += a[0] * b[1] - a[1] * b[0]
    return 0.5 * area


def _ring_is_convex(pts) -> bool:
    opened = _open_ring(pts)
    n = len(opened)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        a, b, c = opened[i], opened[(i + 1) % n], opened[(i + 2) % n]
        cross = ((b[0] - a[0]) * (c[1] - b[1])
                 - (b[1] - a[1]) * (c[0] - b[0]))
        if abs(cross) <= _EPS:
            continue
        s = 1 if cross > 0 else -1
        if sign and s != sign:
            return False
        sign = s
    return True


def _as_ccw_open(pts) -> list:
    opened = _open_ring(pts)
    if _ring_signed_area(opened) < 0.0:
        opened = list(reversed(opened))
    return opened


def _keep_conformed_inside_original(conformed, original) -> list:
    """Re-clip a conformed ring to the original face (S3).

    Sutherland–Hodgman needs a convex clipper. A failed or
    non-convex clip keeps ``original`` so the region is not dropped
    and an empty clip is not invented.
    """
    if len(_open_ring(original)) < 3:
        return original
    if len(_open_ring(conformed)) < 3:
        return original
    if not _ring_is_convex(original):
        return conformed
    clipped = _clip_poly_convex(conformed, _as_ccw_open(original))
    if len(_open_ring(clipped)) < 3:
        return original
    return clipped


def _kept_intervals(breaks) -> list:
    ordered = sorted(breaks, key=lambda item: item.start)
    intervals = []
    prev = None
    for brk in ordered:
        intervals.append((prev, brk.start))
        prev = brk.end
    intervals.append((prev, None))
    return intervals


def _split_region_breaks(outer, holes, breaks) -> list:
    axis = breaks[0].axis
    out = []
    for lo, hi in _kept_intervals(breaks):
        kept_outer = _clip_poly_axis(outer, axis, lo=lo, hi=hi)
        if len(kept_outer) < 3:
            continue
        kept_holes = []
        for hole in holes:
            clipped = _clip_poly_axis(hole, axis, lo=lo, hi=hi)
            if len(clipped) >= 3:
                kept_holes.append(clipped)
        out.append((kept_outer, kept_holes))
    return out


def _clip_region_crop(outer, holes, crop):
    if crop.kind == 'rectangle':
        # A hole that fully encloses the crop is the rectangle
        # counterpart of ``_ring_contains_disk``: the crop sits in
        # the bore, so the cropped face is empty. The two-pass
        # axis clip would otherwise keep the window (S2) and
        # invent a zero-area region #3485 keys off as [].
        # Corner-in is not enough on a concave hole (#3487 N5): a
        # bay can cover every crop corner and still leave material.
        # Containment then falls through; the same axis clip keeps
        # that bay, including disconnected pieces of it.
        for hole in holes:
            if _ring_contains_rect(
                    hole, crop.xmin, crop.ymin, crop.xmax, crop.ymax):
                return None
        pts = list(outer)
        pts = _clip_poly_axis(pts, 0, lo=crop.xmin, hi=crop.xmax)
        pts = _clip_poly_axis(pts, 1, lo=crop.ymin, hi=crop.ymax)
        if len(pts) < 3:
            return None
        kept_holes = []
        for hole in holes:
            hp = _clip_poly_axis(hole, 0, lo=crop.xmin, hi=crop.xmax)
            hp = _clip_poly_axis(hp, 1, lo=crop.ymin, hi=crop.ymax)
            if len(hp) >= 3:
                kept_holes.append(hp)
        return pts, kept_holes
    clipper = _circle_polygon(crop.center, crop.radius)
    # A hole that fully encloses the disk is the mirror of the
    # outer-encloses case: the crop sits in the bore, so the
    # cropped face is empty.
    for hole in holes:
        if _ring_contains_disk(hole, crop.center, crop.radius):
            return None
    pts = _clip_poly_convex(outer, clipper)
    if len(pts) < 3:
        # A face that fully encloses the disk has every outer edge
        # outside the circle. Keep the disk so hatch does not vanish.
        if _ring_contains(outer, crop.center):
            pts = list(clipper) + [clipper[0]]
        else:
            return None
    kept_holes = []
    for hole in holes:
        hp = _clip_poly_convex(hole, clipper)
        if len(hp) >= 3:
            kept_holes.append(hp)
    return pts, kept_holes


def _clip_poly_axis(points, axis, *, lo=None, hi=None) -> list:
    """Sutherland–Hodgman against an axis-aligned slab.

    Lo and hi are separate half-planes. A single pass with both
    bounds drops an edge whose ends lie outside the slab but that
    still crosses it (a long bar cropped to a middle window).
    """
    pts = list(points)
    if lo is not None:
        pts = _clip_axis_bound(pts, axis, bound=lo, keep_ge=True)
    if hi is not None:
        pts = _clip_axis_bound(pts, axis, bound=hi, keep_ge=False)
    if len(pts) < 3:
        return []
    if not _same_point(pts[0], pts[-1]):
        pts.append(pts[0])
    return pts


def _clip_axis_bound(points, axis, *, bound, keep_ge) -> list:
    if not points:
        return []
    pts = list(points)
    if len(pts) >= 2 and _same_point(pts[0], pts[-1]):
        pts = pts[:-1]
    if not pts:
        return []

    def inside(point) -> bool:
        coord = float(point[axis])
        if keep_ge:
            return coord >= bound - _EPS
        return coord <= bound + _EPS

    def hit(a, b):
        sa, sb = float(a[axis]), float(b[axis])
        span = sb - sa
        if abs(span) <= _EPS:
            return a
        t = (bound - sa) / span
        return _lerp(a, b, t)

    out = []
    prev = pts[-1]
    prev_in = inside(prev)
    for curr in pts:
        curr_in = inside(curr)
        if curr_in:
            if not prev_in:
                out.append(hit(prev, curr))
            out.append(curr)
        elif prev_in:
            out.append(hit(prev, curr))
        prev = curr
        prev_in = curr_in
    return out


def _circle_polygon(center, radius, n=_CIRCLE_SAMPLES) -> list:
    cx, cy = center
    return [
        (cx + radius * math.cos(2.0 * math.pi * i / n),
         cy + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]


def _clip_poly_convex(subject, clipper) -> list:
    """Sutherland–Hodgman against a convex CCW clip polygon."""
    output = list(subject)
    if len(output) >= 2 and _same_point(output[0], output[-1]):
        output = output[:-1]
    if not output or len(clipper) < 3:
        return []
    n = len(clipper)
    for i in range(n):
        a = clipper[i]
        b = clipper[(i + 1) % n]
        output = _clip_poly_halfplane(output, a, b)
        if not output:
            return []
    if not _same_point(output[0], output[-1]):
        output.append(output[0])
    return output


def _clip_poly_halfplane(points, a, b) -> list:
    """Keep the left side of directed edge ``a``→``b`` (CCW clipper)."""
    if not points:
        return []
    pts = list(points)
    if len(pts) >= 2 and _same_point(pts[0], pts[-1]):
        pts = pts[:-1]
    if not pts:
        return []

    def inside(p) -> bool:
        return ((b[0] - a[0]) * (p[1] - a[1])
                - (b[1] - a[1]) * (p[0] - a[0])) >= -_EPS

    def hit(p, q):
        dx, dy = q[0] - p[0], q[1] - p[1]
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = dx * ey - dy * ex
        if abs(den) <= _EPS:
            return p
        t = ((a[0] - p[0]) * ey - (a[1] - p[1]) * ex) / den
        return _lerp(p, q, t)

    out = []
    prev = pts[-1]
    prev_in = inside(prev)
    for curr in pts:
        curr_in = inside(curr)
        if curr_in:
            if not prev_in:
                out.append(hit(prev, curr))
            out.append(curr)
        elif prev_in:
            out.append(hit(prev, curr))
        prev = curr
        prev_in = curr_in
    return out


def display_point(point, breaks) -> tuple:
    """Source-local point → display-local point."""
    if not breaks:
        return (float(point[0]), float(point[1]))
    x, y = float(point[0]), float(point[1])
    axis = breaks[0].axis
    coord = x if axis == 0 else y
    shifted = _display_coord(coord, breaks)
    if axis == 0:
        return (shifted, y)
    return (x, shifted)


def source_point(point, breaks) -> tuple:
    """Display-local point → source-local point."""
    if not breaks:
        return (float(point[0]), float(point[1]))
    x, y = float(point[0]), float(point[1])
    axis = breaks[0].axis
    coord = x if axis == 0 else y
    restored = _source_coord(coord, breaks)
    if axis == 0:
        return (restored, y)
    return (x, restored)


def point_in_removed_span(point, breaks):
    """The break that contains ``point``, or None."""
    if not breaks:
        return None
    axis = breaks[0].axis
    coord = float(point[axis])
    for brk in breaks:
        if brk.start + _EPS < coord < brk.end - _EPS:
            return brk
    return None


def _refuse_outside(data: HiddenLineData, breaks) -> None:
    bbox = data.bbox
    if bbox is None:
        data.recompute_bbox()
        bbox = data.bbox
    if bbox is None:
        raise InvalidBreakError(
            'The break cannot be applied; the view has no visible geometry.'
        )
    lo = (bbox[0], bbox[1])
    hi = (bbox[2], bbox[3])
    for brk in breaks:
        axis = brk.axis
        if brk.start < lo[axis] - _EPS or brk.end > hi[axis] + _EPS:
            raise InvalidBreakError(
                f'The break ({brk.start:.3f}, {brk.end:.3f}) is outside the view.'
            )


def _transform_polylines(polylines, breaks, crop) -> list:
    out = []
    for poly in polylines:
        out.extend(_transform_one(poly, breaks, crop))
    return out


def _transform_one(poly, breaks, crop) -> list:
    curve = getattr(poly, 'curve', None)
    original = list(poly)
    pieces = [original]
    wholly = True
    if crop is not None:
        clipped = []
        for piece in pieces:
            clipped.extend(_clip_to_crop(piece, crop))
        if len(clipped) != 1 or not _same_polyline(clipped[0], original):
            wholly = False
            curve = None
        pieces = clipped
    if breaks:
        split = []
        for piece in pieces:
            split.extend(_clip_to_breaks(piece, breaks))
        if len(split) != 1 or (pieces and not _same_polyline(split[0], pieces[0])):
            wholly = False
            curve = None
        pieces = [_shift_polyline(piece, breaks) for piece in split]
        if wholly and curve is not None:
            curve = _shift_curve(curve, breaks)
    result = []
    for piece in pieces:
        if len(piece) >= 2:
            result.append(ProjectedPolyline(piece, curve=curve if wholly else None))
    return result


def _same_polyline(a, b) -> bool:
    if len(a) != len(b):
        return False
    return all(_same_point(p, q) for p, q in zip(a, b))


def _shift_curve(curve, breaks):
    if curve is None:
        return None
    kind = curve.kind
    if kind == 'circle':
        return ProjectedCurve(
            kind='circle',
            center=display_point(curve.center, breaks),
            radius=curve.radius,
        )
    if kind == 'arc':
        return ProjectedCurve(
            kind='arc',
            center=display_point(curve.center, breaks),
            radius=curve.radius,
            start_angle=curve.start_angle,
            end_angle=curve.end_angle,
        )
    if kind == 'line' and curve.start is not None and curve.end is not None:
        return ProjectedCurve(
            kind='line',
            start=display_point(curve.start, breaks),
            end=display_point(curve.end, breaks),
        )
    if kind == 'ellipse' and curve.center is not None:
        return ProjectedCurve(
            kind='ellipse',
            center=display_point(curve.center, breaks),
            major_axis=curve.major_axis,
            ratio=curve.ratio,
            start_param=curve.start_param,
            end_param=curve.end_param,
        )
    return None


def _clip_to_crop(points, crop) -> list:
    if crop.kind == 'rectangle':
        return _clip_polyline_rect(
            points, crop.xmin, crop.ymin, crop.xmax, crop.ymax)
    return _clip_polyline_circle(points, crop.center, crop.radius)


def _clip_to_breaks(points, breaks) -> list:
    if len(points) < 2:
        return []
    axis = breaks[0].axis
    cuts = []
    for brk in breaks:
        cuts.append(brk.start)
        cuts.append(brk.end)
    pieces = []
    current = [points[0]]
    for start, end in zip(points, points[1:]):
        for a, b in _split_segment_at(start, end, axis, cuts):
            mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
            if _inside_removed(mid[axis], breaks):
                if len(current) >= 2:
                    pieces.append(current)
                current = [b]
                continue
            if current and _same_point(current[-1], a):
                current.append(b)
            else:
                if len(current) >= 2:
                    pieces.append(current)
                current = [a, b]
    if len(current) >= 2:
        pieces.append(current)
    return pieces


def _split_segment_at(start, end, axis, cuts):
    """Sub-segments of ``start``–``end`` split at axis values in ``cuts``."""
    s = start[axis]
    e = end[axis]
    span = e - s
    ts = [0.0, 1.0]
    if abs(span) > _EPS:
        for cut in cuts:
            t = (cut - s) / span
            if _EPS < t < 1.0 - _EPS:
                ts.append(t)
    ts = sorted(set(_quant(t) for t in ts))
    out = []
    for t0, t1 in zip(ts, ts[1:]):
        out.append((_lerp(start, end, t0), _lerp(start, end, t1)))
    return out


def _inside_removed(coord, breaks) -> bool:
    return any(brk.start + _EPS < coord < brk.end - _EPS for brk in breaks)


def _display_coord(coord, breaks) -> float:
    shift = 0.0
    for brk in sorted(breaks, key=lambda item: item.start):
        if coord >= brk.end - _EPS:
            shift += brk.removed - brk.gap
    return coord - shift


def _source_coord(display, breaks) -> float:
    shift = 0.0
    for brk in sorted(breaks, key=lambda item: item.start):
        left = brk.start - shift
        right = left + brk.gap
        if display <= left + _EPS:
            return display + shift
        if display < right - _EPS:
            if display - left <= right - display:
                return brk.start
            return brk.end
        shift += brk.removed - brk.gap
    return display + shift


def _shift_polyline(points, breaks) -> list:
    return [display_point(pt, breaks) for pt in points]


def _clip_polyline_rect(points, xmin, ymin, xmax, ymax) -> list:
    if len(points) < 2:
        return []
    pieces = []
    current = []
    for start, end in zip(points, points[1:]):
        clipped = _clip_segment_rect(start, end, xmin, ymin, xmax, ymax)
        if clipped is None:
            if len(current) >= 2:
                pieces.append(current)
            current = []
            continue
        a, b = clipped
        if current and _same_point(current[-1], a):
            current.append(b)
        else:
            if len(current) >= 2:
                pieces.append(current)
            current = [a, b]
    if len(current) >= 2:
        pieces.append(current)
    return pieces


def _clip_segment_rect(p, q, xmin, ymin, xmax, ymax):
    """Liang–Barsky. ``None`` when the segment misses the rectangle."""
    dx = q[0] - p[0]
    dy = q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for p_i, q_i in (
        (-dx, p[0] - xmin),
        (dx, xmax - p[0]),
        (-dy, p[1] - ymin),
        (dy, ymax - p[1]),
    ):
        if abs(p_i) < _EPS:
            if q_i < -_EPS:
                return None
            continue
        t = q_i / p_i
        if p_i < 0.0:
            if t > t1:
                return None
            if t > t0:
                t0 = t
        else:
            if t < t0:
                return None
            if t < t1:
                t1 = t
    if t1 < t0:
        return None
    return (_lerp(p, q, t0), _lerp(p, q, t1))


def _clip_polyline_circle(points, center, radius) -> list:
    if len(points) < 2:
        return []
    pieces = []
    current = []
    for start, end in zip(points, points[1:]):
        clipped = _clip_segment_circle(start, end, center, radius)
        if clipped is None:
            if len(current) >= 2:
                pieces.append(current)
            current = []
            continue
        a, b = clipped
        if current and _same_point(current[-1], a):
            current.append(b)
        else:
            if len(current) >= 2:
                pieces.append(current)
            current = [a, b]
    if len(current) >= 2:
        pieces.append(current)
    return pieces


def _clip_segment_circle(p, q, center, radius):
    cx, cy = center
    dx = q[0] - p[0]
    dy = q[1] - p[1]
    fx = p[0] - cx
    fy = p[1] - cy
    a = dx * dx + dy * dy
    b = 2.0 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - radius * radius
    inside_p = c <= _EPS
    inside_q = ((q[0] - cx) ** 2 + (q[1] - cy) ** 2) <= radius * radius + _EPS
    if a <= _EPS:
        return (p, q) if inside_p else None
    disc = b * b - 4.0 * a * c
    ts = [0.0, 1.0]
    if disc >= 0.0:
        root = math.sqrt(max(disc, 0.0))
        t_a = (-b - root) / (2.0 * a)
        t_b = (-b + root) / (2.0 * a)
        for t in (t_a, t_b):
            if _EPS < t < 1.0 - _EPS:
                ts.append(t)
    ts = sorted(set(_quant(t) for t in ts))
    kept = []
    for t0, t1 in zip(ts, ts[1:]):
        mid = _lerp(p, q, 0.5 * (t0 + t1))
        if (mid[0] - cx) ** 2 + (mid[1] - cy) ** 2 <= radius * radius + _EPS:
            kept.append((_lerp(p, q, t0), _lerp(p, q, t1)))
    if not kept:
        if inside_p and inside_q:
            return (p, q)
        return None
    return (kept[0][0], kept[-1][1])


def _point_in_crop(point, crop) -> bool:
    x, y = float(point[0]), float(point[1])
    if crop.kind == 'rectangle':
        return (crop.xmin - _EPS <= x <= crop.xmax + _EPS
                and crop.ymin - _EPS <= y <= crop.ymax + _EPS)
    return math.hypot(x - crop.center[0], y - crop.center[1]) <= crop.radius + _EPS


def _transform_edge_endpoints(endpoints, breaks, crop) -> dict:
    out = {}
    for key, value in endpoints.items():
        mapped = _map_endpoint_value(value, breaks, crop)
        if mapped is not None:
            out[key] = mapped
    return out


def _map_endpoint_value(value, breaks, crop):
    if isinstance(value, (list, tuple)) and value:
        if isinstance(value[0], (list, tuple)) and len(value[0]) >= 2:
            pts = []
            for pt in value:
                if crop is not None and not _point_in_crop(pt, crop):
                    continue
                if breaks and _inside_removed(float(pt[breaks[0].axis]), breaks):
                    continue
                pts.append(display_point(pt, breaks) if breaks else (float(pt[0]), float(pt[1])))
            if not pts:
                return None
            return type(value)(pts) if not isinstance(value, list) else pts
        if len(value) >= 2 and not isinstance(value[0], (list, tuple)):
            if crop is not None and not _point_in_crop(value, crop):
                return None
            if breaks and _inside_removed(float(value[breaks[0].axis]), breaks):
                return None
            return display_point(value, breaks) if breaks else (float(value[0]), float(value[1]))
    return value


def _visible_and_hidden(data: HiddenLineData) -> list:
    return (
        list(data.visible_sharp) + list(data.visible_smooth)
        + list(data.visible_outline) + list(data.hidden_sharp)
        + list(data.hidden_smooth)
    )


def _station_span(data: HiddenLineData, axis: int, station: float, overrun: float):
    """Cross-axis extent of source geometry at ``station``, plus overrun."""
    cross = 1 - axis
    lo = float('inf')
    hi = float('-inf')
    for poly in _visible_and_hidden(data):
        pts = list(poly)
        for a, b in zip(pts, pts[1:]):
            sa, sb = float(a[axis]), float(b[axis])
            if abs(sb - sa) <= _EPS:
                if abs(sa - station) <= _EPS:
                    lo = min(lo, float(a[cross]), float(b[cross]))
                    hi = max(hi, float(a[cross]), float(b[cross]))
                continue
            t = (station - sa) / (sb - sa)
            if -_EPS <= t <= 1.0 + _EPS:
                pt = _lerp(a, b, min(1.0, max(0.0, t)))
                lo = min(lo, float(pt[cross]))
                hi = max(hi, float(pt[cross]))
    if lo > hi:
        return None
    return lo - overrun, hi + overrun


def _crop_side_cuts(data, crop, axis, station) -> bool:
    """True when source geometry exists on both sides of this clip edge."""
    bbox = data.bbox
    if bbox is None:
        data.recompute_bbox()
        bbox = data.bbox
    if bbox is None:
        return False
    lo, hi = bbox[axis], bbox[axis + 2]
    if crop.kind == 'rectangle':
        if axis == 0:
            inside_lo, inside_hi = crop.xmin, crop.xmax
        else:
            inside_lo, inside_hi = crop.ymin, crop.ymax
        if abs(station - inside_lo) <= _EPS:
            return lo < station - _EPS
        if abs(station - inside_hi) <= _EPS:
            return hi > station + _EPS
    return lo < station - _EPS < hi


def _crop_cut_marks(data: HiddenLineData, crop, scale) -> list:
    """Cut-edge marks. The clip shape is not drawn as a ruled outline."""
    overrun = _view_mm(_MARK_OVERRUN_MM, scale)
    style = crop.style
    marks = []
    if crop.kind == 'rectangle':
        sides = (
            (0, crop.xmin, crop.ymin, crop.ymax),
            (0, crop.xmax, crop.ymin, crop.ymax),
            (1, crop.ymin, crop.xmin, crop.xmax),
            (1, crop.ymax, crop.xmin, crop.xmax),
        )
        for axis, station, side_lo, side_hi in sides:
            if not _crop_side_cuts(data, crop, axis, station):
                continue
            span = _station_span(data, axis, station, overrun)
            if span is None:
                continue
            lo = max(span[0], side_lo - overrun)
            hi = min(span[1], side_hi + overrun)
            mark = _mark_line(style, axis == 0, station, lo, hi, scale)
            if mark:
                marks.append(ProjectedPolyline(mark))
        return marks
    # Circle: freehand/zigzag along the clip where it meets the part.
    # Style each run separately so the ends stay on the exact circle
    # (S3). Hatch is conformed to these same polylines (B1).
    # Never attach curve='circle' — a break would make that a false
    # full circle in DXF.
    cx, cy = crop.center
    r = crop.radius
    bbox = data.bbox
    if bbox is None:
        data.recompute_bbox()
        bbox = data.bbox
    samples = _circle_polygon((cx, cy), r)
    if bbox is None:
        runs = [samples]
    else:
        pad = overrun + r * 0.05

        def in_pad(point) -> bool:
            return (bbox[0] - pad <= point[0] <= bbox[2] + pad
                    and bbox[1] - pad <= point[1] <= bbox[3] + pad)

        inside = [in_pad(p) for p in samples]
        if not any(inside):
            return []
        if all(inside):
            runs = [samples]
        else:
            # Start at a pad-gap so runs come out in CCW order
            # around the circle. ``_inward_styled_on_arc`` selects
            # samples by polar angle on ``a``→``b``, so a
            # concatenated-run index walk no longer jumps the gap
            # (N3).
            start = inside.index(False)
            runs = []
            current = []
            n = len(samples)
            for k in range(n):
                i = (start + k) % n
                if inside[i]:
                    current.append(samples[i])
                elif current:
                    runs.append(current)
                    current = []
            if current:
                runs.append(current)
    for run in runs:
        if len(run) < 2:
            continue
        if style == 'zigzag':
            marks.append(ProjectedPolyline(_zigzag_along(run, scale)))
        else:
            marks.append(ProjectedPolyline(_freehand_along(run, scale)))
    return marks


def _break_marks(source: HiddenLineData, breaks, scale) -> tuple:
    """``(long_marks, short_marks)`` in display-local millimetres."""
    overrun = _view_mm(_MARK_OVERRUN_MM, scale)
    long_marks = []
    short_marks = []
    shift = 0.0
    for brk in sorted(breaks, key=lambda item: item.start):
        left = brk.start - shift
        right = left + brk.gap
        for at, station in ((left, brk.start), (right, brk.end)):
            span = _station_span(source, brk.axis, station, overrun)
            if span is None:
                bbox = source.bbox
                if bbox is None:
                    continue
                span = (bbox[1], bbox[3]) if brk.axis == 0 else (bbox[0], bbox[2])
            lo, hi = span
            mark = _mark_line(brk.style, brk.axis == 0, at, lo, hi, scale)
            if mark is None or len(mark) < 2:
                continue
            target = short_marks if brk.style == 'freehand' else long_marks
            target.append(ProjectedPolyline(mark))
        shift += brk.removed - brk.gap
    return long_marks, short_marks


def _mark_line(style, vertical, at, lo, hi, scale):
    if hi - lo <= _EPS:
        return None
    if style == 'straight':
        if vertical:
            return [(at, lo), (at, hi)]
        return [(lo, at), (hi, at)]
    if style == 'freehand':
        return _wave(
            at, lo, hi, vertical,
            _view_mm(_FREEHAND_AMPLITUDE_MM, scale), periods=1)
    return _zigzag(at, lo, hi, vertical, scale)


def _zigzag(at, lo, hi, vertical, scale):
    points = []
    span = hi - lo
    pitch = _view_mm(_ZIGZAG_PITCH_MM, scale)
    amp = _view_mm(_ZIGZAG_AMPLITUDE_MM, scale)
    steps = max(2, int(math.ceil(span / pitch)))
    sign = 1.0
    for i in range(steps + 1):
        t = lo + span * i / steps
        offset = 0.0 if i in (0, steps) else sign * amp
        sign = -sign
        if vertical:
            points.append((at + offset, t))
        else:
            points.append((t, at + offset))
    return points


def _wave(at, lo, hi, vertical, amplitude, periods):
    points = []
    samples = max(16, int((hi - lo) / 0.5) if hi > lo else 16)
    for i in range(samples + 1):
        u = i / samples
        t = lo + (hi - lo) * u
        offset = amplitude * math.sin(2.0 * math.pi * periods * u)
        if vertical:
            points.append((at + offset, t))
        else:
            points.append((t, at + offset))
    return points


def _zigzag_along(samples, scale):
    amp = _view_mm(_ZIGZAG_AMPLITUDE_MM, scale)
    points = []
    sign = 1.0
    n = len(samples)
    for i, (x, y) in enumerate(samples):
        if i in (0, n - 1):
            points.append((x, y))
            continue
        dx = samples[i][0] - samples[i - 1][0]
        dy = samples[i][1] - samples[i - 1][1]
        mag = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / mag, dx / mag
        points.append((x + sign * amp * nx, y + sign * amp * ny))
        sign = -sign
    return points


def _freehand_along(samples, scale):
    amp = _view_mm(_FREEHAND_AMPLITUDE_MM, scale)
    points = []
    n = max(len(samples) - 1, 1)
    for i, (x, y) in enumerate(samples):
        if i in (0, len(samples) - 1):
            points.append((x, y))
            continue
        dx = samples[i][0] - samples[i - 1][0]
        dy = samples[i][1] - samples[i - 1][1]
        mag = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / mag, dx / mag
        offset = amp * math.sin(2.0 * math.pi * i / n)
        points.append((x + offset * nx, y + offset * ny))
    return points


def _lerp(p, q, t):
    return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))


def _same_point(a, b) -> bool:
    return abs(a[0] - b[0]) <= 1e-8 and abs(a[1] - b[1]) <= 1e-8


def _quant(t: float) -> float:
    return 0.0 if abs(t) < _EPS else (1.0 if abs(t - 1.0) < _EPS else t)


def _ring_contains_rect(ring, xmin, ymin, xmax, ymax) -> bool:
    """True when ``ring`` fully contains the axis-aligned rectangle.

    Corner-in is sufficient for a convex ring. A concave ring can
    cover every corner and still leave material in a bay (#3487 N5),
    so the ring must also stay out of the open rectangle. Boundary
    contact and a repeated closing vertex are not an interior hit.
    """
    for point in (
        (xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax),
    ):
        if not _point_on_or_in_ring(ring, point):
            return False
    if _ring_is_convex(ring):
        return True
    return not _ring_meets_open_rect(ring, xmin, ymin, xmax, ymax)


def _ring_meets_open_rect(ring, xmin, ymin, xmax, ymax) -> bool:
    """True when a ring edge enters the open rectangle (not its boundary)."""
    pts = _open_ring(ring)
    if len(pts) < 3:
        return False
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if _segment_meets_open_rect(a, b, xmin, ymin, xmax, ymax):
            return True
    return False


def _segment_meets_open_rect(a, b, xmin, ymin, xmax, ymax) -> bool:
    """Liang–Barsky against the open rectangle. A touch is not a hit."""
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    dx, dy = bx - ax, by - ay
    lo_x, hi_x = xmin + _EPS, xmax - _EPS
    lo_y, hi_y = ymin + _EPS, ymax - _EPS
    if hi_x <= lo_x or hi_y <= lo_y:
        return False
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, ax - lo_x),
        (dx, hi_x - ax),
        (-dy, ay - lo_y),
        (dy, hi_y - ay),
    ):
        if abs(p) <= _EPS:
            if q < 0.0:
                return False
            continue
        t = q / p
        if p < 0.0:
            if t > t1:
                return False
            if t > t0:
                t0 = t
        else:
            if t < t0:
                return False
            if t < t1:
                t1 = t
    return t0 < t1


def _ring_contains_disk(ring, center, radius) -> bool:
    """True when ``ring`` fully contains the closed disk (crop inside a hole).

    For a simple closed ring, centre-in plus a minimum distance to
    every ring edge of at least ``radius`` is the containment proof.
    Closed tangency is containment; a genuine poke outside is not.
    Sampling the perimeter (or shrinking the radius) is not a proof:
    a notch between sample angles can hide surviving material.

    Degenerate, nonfinite, or otherwise unproved input returns False
    so a crop does not drop hatch. Radius ``<= 0`` stays a refusal.
    """
    try:
        cx, cy = float(center[0]), float(center[1])
        r = float(radius)
    except (TypeError, ValueError, IndexError):
        return False
    if not (math.isfinite(cx) and math.isfinite(cy) and math.isfinite(r)):
        return False
    if r <= 0.0:
        return False
    pts = _disk_ring_vertices(ring)
    if pts is None:
        return False
    if not _disk_point_in_ring(pts, cx, cy):
        return False
    unit = _disk_coord_unit(pts, cx, cy, r)
    # A few ulps of hypot / segment arithmetic. Not an absolute 1e-8:
    # that would swallow a real poke at 1e-9 and is huge at 1e9.
    tol = 64.0 * math.ulp(unit) if unit > 0.0 else 0.0
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        dist = _disk_dist_to_segment(cx, cy, ax, ay, bx, by, unit)
        if not math.isfinite(dist) or dist + tol < r:
            return False
    return True


def _disk_coord_unit(pts, cx, cy, r) -> float:
    unit = max(abs(cx), abs(cy), abs(r))
    for x, y in pts:
        unit = max(unit, abs(x), abs(y))
    return unit


def _disk_same_xy(a, b, unit) -> bool:
    """True when ``a`` and ``b`` are the same vertex at ``unit``'s ulp."""
    tol = 8.0 * math.ulp(unit) if unit > 0.0 else 0.0
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _disk_ring_vertices(ring):
    """Open simple-ring vertices, or ``None`` when the ring is unproved.

    Strips repeated closing points with a scale-aware tolerance rather
    than ``_same_point``'s 1e-8, which collapses a 1e-9 square. Does
    not treat a near-zero edge as clearance: the caller measures every
    remaining segment, including a collapsed point-edge.
    """
    try:
        raw = list(ring)
    except TypeError:
        return None
    pts = []
    for p in raw:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            return None
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        pts.append((x, y))
    if not pts:
        return None
    unit = 0.0
    for x, y in pts:
        unit = max(unit, abs(x), abs(y))
    while len(pts) >= 2 and _disk_same_xy(pts[0], pts[-1], unit):
        pts.pop()
    if len(pts) < 3:
        return None
    return pts


def _disk_point_in_ring(pts, x, y) -> bool:
    """Even-odd test on an already-open vertex list."""
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y):
            at = (xj - xi) * (y - yi) / ((yj - yi) or 1.0) + xi
            if x < at:
                inside = not inside
        j = i
    return inside


def _disk_dist_to_segment(cx, cy, ax, ay, bx, by, unit) -> float:
    """Distance from ``(cx, cy)`` to segment ``a``→``b``.

    A fixed ``span <= 1e-18`` (as in ``_dist_point_to_seg``) would
    collapse a real 1e-9 edge and, at 1e9, is not the representable
    length floor. Collapse only an edge shorter than a few ulps of
    ``unit``; otherwise the closest point on the segment is used.
    """
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    min_len = 8.0 * math.ulp(unit) if unit > 0.0 else 0.0
    if not math.isfinite(span) or span <= min_len * min_len:
        return math.hypot(cx - ax, cy - ay)
    t = ((cx - ax) * dx + (cy - ay) * dy) / span
    if t <= 0.0:
        return math.hypot(cx - ax, cy - ay)
    if t >= 1.0:
        return math.hypot(cx - bx, cy - by)
    return math.hypot(cx - (ax + t * dx), cy - (ay + t * dy))


def _dist_point_to_seg(point, a, b) -> float:
    x, y = float(point[0]), float(point[1])
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return math.hypot(x - a[0], y - a[1])
    t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / span))
    return math.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy))


#: Strict-open orientation floor for ``_open_segments_cross``.
_ORIENT_EPS: float = 1e-12


def _open_segments_cross(a1, a2, b1, b2) -> bool:
    """Strict proper intersection. Touch or collinear overlap is not."""
    def orient(p, q, r):
        return ((q[0] - p[0]) * (r[1] - p[1])
                - (q[1] - p[1]) * (r[0] - p[0]))

    o1 = orient(a1, a2, b1)
    o2 = orient(a1, a2, b2)
    o3 = orient(b1, b2, a1)
    o4 = orient(b1, b2, a2)
    eps = _ORIENT_EPS
    return (
        ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps))
        and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps))
    )


def _open_segment_crosses_ring(ring, start, dest) -> bool:
    """True when ``start``→``dest`` hits a ring edge before ``dest``.

    That is the first interior crossing: a jump into the other leg
    of a U (S3). A touch at ``start`` (the vertex already on the
    ring) is not a crossing.
    """
    pts = _open_ring(ring)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if _open_segments_cross(start, dest, a, b):
            return True
    return False


def _point_on_or_in_ring(ring, point, tol=1e-8, from_point=None) -> bool:
    """On or in ``ring``, and not past the first crossing from ``from_point``."""
    if from_point is not None and _open_segment_crosses_ring(
            ring, from_point, point):
        return False
    if _ring_contains(ring, point):
        return True
    pts = _open_ring(ring)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if _dist_point_to_seg(point, a, b) <= tol:
            return True
    return False


def _ring_contains(ring, point) -> bool:
    """Even-odd test. ``ring`` may repeat its first vertex."""
    x, y = float(point[0]), float(point[1])
    pts = list(ring)
    if len(pts) >= 2 and _same_point(pts[0], pts[-1]):
        pts = pts[:-1]
    if len(pts) < 3:
        return False
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y):
            at = (xj - xi) * (y - yi) / ((yj - yi) or 1.0) + xi
            if x < at:
                inside = not inside
        j = i
    return inside
