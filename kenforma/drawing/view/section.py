"""
kenforma.drawing.view.section
=============================
``SectionView`` — an orthographic view through a cutting plane, with
the material on the near side of the plane removed and the resulting
cut surfaces hatched per Y14.2 §6.3.4 / ISO 128-50.

How it works
------------
``SectionView`` extends ``OrthographicView`` and reuses the entire HLR
pipeline. The only difference is *what shape* gets projected:

  - ``OrthographicView.hidden_line_data()`` projects ``part``'s full
    compound.
  - ``SectionView.hidden_line_data()`` evaluates the part to its
    compound, intersects it with the half-space *behind* the cutting
    plane (``BRepAlgoAPI_Common`` with a half-space solid), then
    projects the clipped result. Face-on, uncovered cut-face wires
    HLR missed are restored. Remaining 3D edges beyond the plane
    stay (ASME Y14.3), including edges that project into a hole of
    the cut (a counterbore floor). ``show_beyond_cut=False`` drops
    those remaining edges and draws only the cut-face wires plus
    hatch.

Everything downstream — face binding, polyline extraction, view.endpoint,
view.move_to, SVG rendering of visible/hidden edges — works without
modification. The SVG backend's ``render_view`` dispatches on type:
``SectionView`` instances get an extra hatching pass on top of the
standard HLR output.

Hatching is a SectionView attribute, not a separate Annotation type
(per the B2 design decision — see the commit message).
``hatch_enabled`` and ``hatch_spacing_mm`` are uniform across cut
faces; ``hatch_angle_deg`` is the preferred angle (45°) and
``_hatching`` picks one angle for the whole body from long
straight edges (Y14.2). Circles are angle-neutral. Thin sections
that cannot hold two hatch lines are filled solid.

Cut-face identification
-----------------------
After the boolean cut, ``identify_cut_faces`` walks every face in the
clipped shape and keeps planar faces whose plane coincides with the
cutting plane (within tolerance). Robust across pythonocc versions
(no reliance on ``BRepAlgoAPI.Modified()``); the trade-off is that a
pre-existing face on the part lying exactly on the cutting plane will
be misidentified as a cut face. Rare in practice; ``hatch_enabled=False``
is the escape hatch.

Conceptual overlap with UI backlog #1
-------------------------------------
The 3D-viewport interactive section view (``docs/ui-backlog.md``)
shares the half-space-clip machinery in
``kenforma/drawing/view/_section_cut.py``. A future UI implementation
should consume ``clip_compound_to_half_space`` directly rather than
duplicating the OCC plumbing.
"""

from __future__ import annotations

import inspect
import logging
import math
import string
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.layout.lead_rulings import (
    CENTRELINE_RULES,
    cutting_plane_style_for,
)
from kenforma.drawing.view._hidden_line import (
    HiddenLineData,
    HLRError,
    HLRUnavailableError,
    _project_compound,
    _occ_available,
    screen_right,
)
from kenforma.drawing.view._hatching import (
    DEFAULT_HATCH_ANGLE_DEG,
    DEFAULT_HATCH_SPACING_MM,
)

if TYPE_CHECKING:
    from kenforma.part import Part

logger = logging.getLogger(__name__)


# ── Cutting-plane letters ─────────────────────────────────────────────────────
#
# Letter source (closes the residual of decisions.md item 6):
#
#   A ``SectionView.label`` **names the cutting plane**, the way Y14.3
#   §6's "A-A" names the plane, not the sheet. The author writes it.
#   Two sheets of one drawing set that show the same plane use the
#   same letter — that is why both ``sae_manifold`` sheets are A.
#
#   If the author leaves ``label`` unset, ``Drawing.view()`` stamps the
#   next unused letter on that sheet (A, B, … Z, then AA). A view
#   rendered with no drawing at all falls back to A, so a lone section
#   still captions ``SECTION A-A``.
#
#   Y14.5 §1.4(f) is a different question: the *same feature of size*
#   must not be dimensioned on two controlled sheets. Both manifold
#   sheets still carry the same two port depths; which sheet keeps
#   them is the remaining split, named on the sheets themselves.

#: View-title size, matching ``DetailCallout``'s ``DETAIL A``.
SECTION_LABEL_FONT_MM: float = 4.0

#: Gap from the projected geometry's bottom edge to the caption
#: baseline, in sheet mm. Leaves ~2 mm of air under a 4 mm capital.
SECTION_LABEL_GAP_MM: float = 6.0

#: How far the line runs past the parent outline, in sheet mm.
_CUTTING_PLANE_PAST_MM = 3.0

#: |look · plane normal| below this sees the plane edge-on.
_PLANE_EDGE_ON = 0.05

#: Arrow shaft and barb, sheet mm. The shaft points in the viewing direction.
_ARROW_SHAFT_MM = 3.5
_ARROW_BARB_MM = 1.6


def next_section_letter(used) -> str:
    """Next unused cutting-plane letter: A–Z, then AA, AB, … ZZ.

    Y14.3 identifies a cutting plane with a capital letter. I/O/Q are
    reserved for *datums* (Y14.5) and revision letters have their own
    exclusions (Y14.35); neither set applies here, and reusing either
    would skip letters a second section on a sheet is entitled to.
    """
    taken = {str(letter).strip().upper() for letter in used}
    for letter in string.ascii_uppercase:
        if letter not in taken:
            return letter
    for first in string.ascii_uppercase:
        for second in string.ascii_uppercase:
            pair = first + second
            if pair not in taken:
                return pair
    raise ValueError('exhausted section letters through ZZ')


def _clear_hidden_edges(data):
    """Drop hidden strokes from a section's projected edges.

    The cut is the view. A hidden edge behind the plane is not part
    of it. Backends already skip ``hidden_*`` via
    ``categories_for_view``. Clearing only ``hidden_sharp`` and
    ``hidden_smooth`` keeps callers of ``all_hidden`` from drawing a
    second dashed stroke inside the section.

    ``face_to_polylines`` is left intact. In a section, an edge-on
    face may be attached only through the hidden copy of an
    overlapping edge; pruning the map drops that face and skips its
    dimensions.
    """
    data.hidden_sharp = []
    data.hidden_smooth = []
    return data


#: |look · plane normal| at or above this is a face-on section: the
#: camera looks along the cutting-plane normal, so the cut-face wires
#: *are* the outline. 0.95 still counted 10°–18° tilts as face-on
#: (cos 10° ≈ 0.985) and then dropped remaining 3D edges that
#: projected inside the cut hull. 1 − 1e-6 is ~0.08°, which is the
#: look/normal collinearity the projector already treats as along-axis.
_FACE_ON_DOT = 1.0 - 1e-6

#: A projected sample is "on the cut outline" if it sits this close,
#: in view millimetres, to a cut-face wire. Generous next to the
#: 0.07 mm chord of a 32-sample 40 mm arc. Samples farther than this
#: are remaining 3D edges (Y14.3 visible-beyond-plane), including
#: edges that sit in a hole of the cut-face polygons. The face-on
#: leftover drop that treated in-hole samples as untrimmed
#: silhouettes also dropped real edges (B2a: counterbore floor at
#: r=5) and is gone; default-on output matches main HLR on those
#: strokes.
_ON_CUT_WIRE_TOL_MM = 0.5


def _cut_wires_2d(face_regions) -> list:
    """Outer and hole loops of every cut face, in view millimetres."""
    wires = []
    for item in face_regions or ():
        outer, holes = _region_outer_holes(item)
        if outer:
            wires.append(outer)
        for hole in holes or ():
            if hole:
                wires.append(hole)
    return wires


def _point_in_polygon(polygon, point) -> bool:
    """Even-odd inclusion for a 2D ring. Boundary vertices follow the
    ray-cast convention (a horizontal vertex is not a crossing)."""
    if len(polygon) < 3:
        return False
    x, y = point
    inside = False
    n = len(polygon)
    for i in range(n):
        x0, y0 = polygon[i]
        x1, y1 = polygon[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            denom = y1 - y0
            if denom == 0.0:
                continue
            crossing = x0 + (y - y0) * (x1 - x0) / denom
            if x < crossing:
                inside = not inside
    return inside


def _point_in_cut_region(point, regions) -> str:
    """Where ``point`` sits relative to the cut-face polygons.

    ``'material'`` — inside an outer loop and not in a hole (hatched).
    ``'hole'`` — inside a hole loop of some outer (a closed opening).
    ``'outside'`` — a concave bay, a U-opening, or beside the cut.
    """
    for item in regions or ():
        outer, holes = _region_outer_holes(item)
        if not outer or not _point_in_polygon(outer, point):
            continue
        for hole in holes or ():
            if hole and _point_in_polygon(hole, point):
                return 'hole'
        return 'material'
    return 'outside'


def _dist_point_to_segment(point, a, b) -> float:
    x, y = point
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return math.hypot(x - ax, y - ay)
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / span))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


def _dist_point_to_wires(point, wires) -> float:
    best = float('inf')
    for wire in wires:
        if len(wire) < 2:
            continue
        for i in range(len(wire) - 1):
            d = _dist_point_to_segment(point, wire[i], wire[i + 1])
            if d < best:
                best = d
        if wire[0] != wire[-1]:
            d = _dist_point_to_segment(point, wire[-1], wire[0])
            if d < best:
                best = d
    return best


def _untrimmed_on_plane_silhouette(polyline, cut_wires, regions, tol) -> bool:
    """Classify a 2D stroke against the cut polygons.

    Kept as a test helper. The face-on leftover drop no longer
    uses it (B2a): an in-hole remaining edge (counterbore floor)
    classified True here is still a real Y14.3 edge and stays.
    """
    if not polyline:
        return True
    n_far = 0
    n_outside = 0
    for point in polyline:
        if _dist_point_to_wires(point, cut_wires) > tol:
            n_far += 1
        if _point_in_cut_region(point, regions) == 'outside':
            n_outside += 1
    if n_outside:
        return False
    return n_far > 0


def _uncovered_cut_runs(wire, polylines, tol, *, want_far=True, pad=True) -> list:
    """Contiguous runs of ``wire`` against ``polylines``.

    ``want_far=True`` (the restore path) emits samples more than
    ``tol`` from any stroke. HLR of a tilted section can cover part
    of a cut-face wire and miss the rest; treating the wire as
    all-or-nothing then either skipped it (half of eight samples hit)
    or redrew the whole loop. ``pad=True`` includes the adjacent
    covered vertex so the restored stroke meets HLR.

    ``want_far=False, pad=False`` is the clip path: keep only the
    samples that already lie on the cut, so a leftover that is half
    outline and half opening (Block.top across a port) keeps the
    rims and drops the mouth. Closed wires that wrap the seam stay
    one polyline.
    """
    if not wire or len(wire) < 2:
        return []
    closed = wire[0] == wire[-1]
    verts = list(wire[:-1]) if closed and len(wire) > 2 else list(wire)
    if not verts:
        return []
    far = [_dist_point_to_wires(p, polylines) > tol for p in verts]
    if not want_far:
        far = [not flag for flag in far]
    if not any(far):
        return []
    if all(far):
        return [list(wire)]

    n = len(verts)

    def _run_from(start, stop):
        """verts[start:stop] (stop exclusive, may wrap)."""
        if not pad:
            if closed and start > stop:
                run = verts[start:] + verts[:stop]
            else:
                run = verts[start:stop]
        elif closed:
            run = [verts[(start - 1) % n]]
            i = start
            while i != stop:
                run.append(verts[i])
                i = (i + 1) % n
            run.append(verts[stop])
        else:
            lo = max(0, start - 1)
            hi = min(n, stop + 1)
            run = verts[lo:hi]
        out = []
        for p in run:
            if out and p == out[-1]:
                continue
            out.append(p)
        return out if len(out) >= 2 else []

    runs = []
    if closed:
        origin = next(i for i, f in enumerate(far) if not f)
        i = origin
        while True:
            if far[i]:
                j = i
                while far[j]:
                    j = (j + 1) % n
                run = _run_from(i, j)
                if run:
                    runs.append(run)
                i = j
            else:
                i = (i + 1) % n
            if i == origin:
                break
    else:
        i = 0
        while i < n:
            if not far[i]:
                i += 1
                continue
            j = i
            while j < n and far[j]:
                j += 1
            run = _run_from(i, j)
            if run:
                runs.append(run)
            i = j
    return runs


def _restrict_visible_to_cut_wires(data, face_regions):
    """Cut-face-only mode: drop remaining 3D edges beyond the plane.

    ``show_beyond_cut=False`` (Andrew, 2026-11-19): the section draws
    only the cut-face wires plus hatch. Face-map polylines are clipped
    to on-cut runs so ``endpoint`` still binds to remaining rims.
    """
    cut_wires = _cut_wires_2d(face_regions)
    if not cut_wires:
        return data
    tol = _ON_CUT_WIRE_TOL_MM
    data.visible_sharp = [list(wire) for wire in cut_wires]
    data.visible_smooth = []
    data.visible_outline = []
    if data.face_to_polylines:
        clipped = {}
        for face, polylines in data.face_to_polylines.items():
            kept = []
            for pl in polylines:
                kept.extend(_uncovered_cut_runs(
                    pl, cut_wires, tol, want_far=False, pad=False))
            if kept:
                clipped[face] = kept
        data.face_to_polylines = clipped
    data.recompute_bbox()
    return data


def _align_section_visible_to_cut(data, face_regions, look_dir, plane_normal):
    """Keep HLR remaining edges; restore cut-face samples HLR missed.

    Default-on is a full section (ASME Y14.3): the cut face *and*
    visible edges beyond the plane. The face-on leftover drop is
    gone (B2a): it removed real edges that lie in a hole of the
    cut (counterbore floor / thru-hole at r=5) at 0° and 0.08°
    while a 1° tilt kept them. Those strokes match main at every
    look. Mixed leftovers are kept whole, as on main; clip vs
    drop of mixed leftovers is equivalent to this keep.

    Uncovered cut-wire restore stays: a 1° or 10° look can cover
    only part of a cut wire, and bypassing this function (M1)
    drops that tail.
    """
    cut_wires = _cut_wires_2d(face_regions)
    if not cut_wires:
        logger.warning(
            'SectionView has no cut-face wires; falling back to HLR of '
            'the clipped solid (look=%s, plane_normal=%s)',
            look_dir, plane_normal,
        )
        return data

    tol = _ON_CUT_WIRE_TOL_MM
    remaining = data.all_visible()
    for wire in cut_wires:
        for run in _uncovered_cut_runs(wire, remaining, tol):
            data.visible_sharp.append(run)
            remaining.append(run)

    data.recompute_bbox()
    return data


def section_caption(letter: str) -> str:
    """Y14.3 §6 view title: ``SECTION A-A`` from letter ``A``."""
    return f'SECTION {letter}-{letter}'


class EmptyCropWarning(UserWarning):
    """A SectionView crop sat inside a hole and left no cut-face hatch.

    QA1 F1 (#3469): that used to drop the view (no outline, no caption)
    with no warning. ``SectionView.crop`` emits this once per crop and
    keeps the crop profile in the display bbox.
    """


def _empty_crop_stacklevel() -> int:
    """``warnings.warn`` stacklevel that names the author's ``crop()``.

    Skip this module and ``orthographic`` so the warning points at the
    ``view.crop(...)`` line, not the hatch post-process.
    """
    skip = {
        Path(__file__).resolve(),
        Path(inspect.getfile(OrthographicView)).resolve(),
    }
    frame = inspect.currentframe()
    if frame is not None:
        frame = frame.f_back
    level = 1
    while frame is not None:
        try:
            filename = Path(frame.f_code.co_filename).resolve()
        except (OSError, TypeError, ValueError):
            return max(level, 2)
        if filename not in skip:
            return max(level, 2)
        frame = frame.f_back
        level += 1
    return 2


def _crop_profile_bbox(crop) -> tuple:
    if crop.kind == 'rectangle':
        return (crop.xmin, crop.ymin, crop.xmax, crop.ymax)
    cx, cy = crop.center
    r = crop.radius
    return (cx - r, cy - r, cx + r, cy + r)


def _union_bbox(a, b) -> tuple:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _crop_sits_inside_a_hole(view, crop) -> bool:
    """True when the crop disk or rectangle is fully inside a cut-face hole."""
    from kenforma.drawing.view.break_crop import (
        _ring_contains, _ring_contains_disk,
    )

    for item in getattr(view, '_source_cut_face_regions_2d', None) or ():
        if not (
            isinstance(item, (list, tuple))
            and len(item) == 2
            and item[1]
        ):
            continue
        for hole in item[1]:
            if crop.kind == 'circle':
                if _ring_contains_disk(hole, crop.center, crop.radius):
                    return True
                continue
            corners = (
                (crop.xmin, crop.ymin),
                (crop.xmax, crop.ymin),
                (crop.xmax, crop.ymax),
                (crop.xmin, crop.ymax),
            )
            if all(_ring_contains(hole, pt) for pt in corners):
                return True
    return False


def _empty_crop_message(view, crop) -> str:
    name = view.caption() or section_caption(view.resolved_letter())
    if crop.kind == 'rectangle':
        where = (
            f'rectangle ({crop.xmin:.3f}, {crop.ymin:.3f}, '
            f'{crop.xmax:.3f}, {crop.ymax:.3f})'
        )
    else:
        cx, cy = crop.center
        where = f'circle at ({cx:.3f}, {cy:.3f}) r={crop.radius:.3f}'
    if _crop_sits_inside_a_hole(view, crop):
        reason = 'sits inside a hole'
    else:
        reason = 'meets no cut-face material'
    return (
        f'{name}: the crop {where} {reason}. '
        f'The section has no cut-face hatch and no projected edge.'
    )


def _cut_marks_from_hlr(data) -> list:
    """``crop_outline`` / break marks already drawn for this view."""
    marks = []
    for group in (
        data.crop_outline, data.break_marks, data.break_marks_short,
    ):
        marks.extend(list(p) for p in group)
    return marks


def _region_outer_holes(item):
    """Same tuple shapes ``transform_regions`` accepts. Else ``(None, [])``."""
    from kenforma.drawing.view.break_crop import _parse_region_shape

    return _parse_region_shape(item)


def _hatch_source_polylines(src_p, src_r) -> list:
    """Union of hatch outlines used as one fallback bbox for cut marks."""
    sharp = []
    for poly in src_p or ():
        if poly:
            sharp.append(list(poly))
    for item in src_r or ():
        outer, holes = _region_outer_holes(item)
        if outer is None:
            continue
        if outer:
            sharp.append(list(outer))
        for hole in holes:
            if hole:
                sharp.append(list(hole))
    return sharp


def _exact_circle_cut_marks(crop) -> list:
    """Exact crop samples so circle conforming cannot invent a wave.

    ``transform_polylines`` skips conforming when ``cut_marks`` is empty;
    ``transform_regions`` then falls back to ``_style_circle_loop``. The
    exact 64-gon is the clip both already share, so both stay on it.
    """
    from kenforma.drawing.view.break_crop import _circle_polygon

    return [_circle_polygon(crop.center, crop.radius)]


def _plane_through_revolve_axis(view) -> bool:
    """True when the cutting plane contains a revolve axis."""
    part = getattr(view, 'part', None)
    if part is None:
        return False
    from kenforma.drawing.layout.revolved import revolve_axes

    point = tuple(float(c) for c in view.cutting_plane_point)
    normal = tuple(float(c) for c in view.cutting_plane_normal)
    mag = math.sqrt(sum(c * c for c in normal))
    if mag < 1e-12:
        return False
    normal = tuple(c / mag for c in normal)
    for axis in revolve_axes(part):
        direction = axis['direction']
        if abs(sum(a * b for a, b in zip(normal, direction))) > 0.05:
            continue
        origin = axis['point_mm']
        delta = tuple(origin[i] - point[i] for i in range(3))
        if abs(sum(a * b for a, b in zip(delta, normal))) < 0.5:
            return True
    return False


def _unit(vector):
    comps = tuple(float(c) for c in vector)
    mag = math.sqrt(sum(c * c for c in comps))
    if mag < 1e-12:
        return None
    return tuple(c / mag for c in comps)


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b) -> tuple:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _sheet_axes(look) -> tuple:
    """World vectors for sheet +X and +Y.

    The same frame ``projector_for`` builds: ``screen_right`` is +X,
    and ``(-look) × screen_right`` is +Y. This does not construct a
    second projector.
    """
    look = tuple(float(c) for c in look)
    right = screen_right(look)
    neg = tuple(-c for c in look)
    up = _cross(neg, right)
    return right, up


def _view_local(look, point) -> tuple:
    right, up = _sheet_axes(look)
    return (_dot(point, right), _dot(point, up))


def _edge_on_parents(view, normal):
    """Host views that see the cutting plane as a line, in order."""
    host = getattr(view, '_host_views', None) or ()
    found = []
    for other in host:
        if other is view:
            continue
        look = getattr(other, 'effective_look_dir', None)
        if look is None or not hasattr(other, 'to_sheet'):
            continue
        look_u = _unit(look)
        if look_u is None:
            continue
        if abs(_dot(look_u, normal)) > _PLANE_EDGE_ON:
            continue
        found.append(other)
    return found


def _bbox_hits(origin, direction, bbox) -> tuple:
    """Parameters where the line meets the view-local outline."""
    ox, oy = origin
    dx, dy = direction
    xmin, ymin, xmax, ymax = bbox
    hits = []
    pad = 1e-4
    if abs(dx) > 1e-12:
        for edge in (xmin, xmax):
            t = (edge - ox) / dx
            y = oy + t * dy
            if ymin - pad <= y <= ymax + pad:
                hits.append(t)
    if abs(dy) > 1e-12:
        for edge in (ymin, ymax):
            t = (edge - oy) / dy
            x = ox + t * dx
            if xmin - pad <= x <= xmax + pad:
                hits.append(t)
    if len(hits) < 2:
        return None
    return min(hits), max(hits)


def _arrow_segments(end, arrow, along):
    """Shaft and two barbs at one end of the cutting line."""
    ax, ay = arrow
    lx, ly = along
    tip = (end[0] + ax * _ARROW_SHAFT_MM, end[1] + ay * _ARROW_SHAFT_MM)
    back = 2.2
    left = (
        tip[0] - ax * back + lx * _ARROW_BARB_MM,
        tip[1] - ay * back + ly * _ARROW_BARB_MM,
    )
    right = (
        tip[0] - ax * back - lx * _ARROW_BARB_MM,
        tip[1] - ay * back - ly * _ARROW_BARB_MM,
    )
    return tip, ((end, tip), (tip, left), (tip, right))


def _line_on_parent(view, parent, point, normal, look_section, letter):
    data = parent.hidden_line_data()
    bbox = getattr(data, 'bbox', None)
    if bbox is None:
        return None
    xmin, ymin, xmax, ymax = bbox
    if (xmax - xmin) < 1e-6 and (ymax - ymin) < 1e-6:
        return None
    look = _unit(parent.effective_look_dir)
    if look is None:
        return None
    scale = float(parent.effective_scale)
    if scale <= 1e-9:
        return None
    local = _view_local(look, point)
    direction = _view_local(look, _cross(normal, look))
    mag = math.hypot(direction[0], direction[1])
    if mag < 1e-9:
        return None
    du, dv = direction[0] / mag, direction[1] / mag
    span = _bbox_hits(local, (du, dv), bbox)
    if span is None or span[1] - span[0] < 1e-6:
        return None
    extra = _CUTTING_PLANE_PAST_MM / scale
    t0, t1 = span
    a = parent.to_sheet((
        local[0] + (t0 - extra) * du,
        local[1] + (t0 - extra) * dv,
    ))
    b = parent.to_sheet((
        local[0] + (t1 + extra) * du,
        local[1] + (t1 + extra) * dv,
    ))
    arrow = _view_local(look, look_section)
    am = math.hypot(arrow[0], arrow[1])
    if am < 1e-6:
        return None
    au, av = arrow[0] / am, arrow[1] / am
    ldx, ldy = b[0] - a[0], b[1] - a[1]
    lm = math.hypot(ldx, ldy)
    if lm < 1e-6:
        return None
    along = (ldx / lm, ldy / lm)
    segments = [(a, b)]
    texts = []
    for end in (a, b):
        tip, parts = _arrow_segments(end, (au, av), along)
        segments.extend(parts)
        texts.append((
            tip[0] + au * 4.0,
            tip[1] + av * 4.0 - 1.5,
            letter,
        ))
    return {
        'segments': tuple(segments),
        'texts': tuple(texts),
        'letter': letter,
    }


def _chain_strokes(segment, style) -> tuple:
    """``((a, b), width_mm, dash or None)`` for one cutting line.

    ISO 128 keeps the long-dash-dot chain thin and caps each end
    with a thick solid. ASME Y14.2 is one thick phantom stroke.
    A straight plane has no bend; the two ends are the direction
    changes Lead named. There is no fixed-length stand-in: the
    segment is the projected plane.
    """
    (a, b) = segment
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    end = float(style.end_length_mm)
    if length < 1e-6 or end <= 0.0 or length <= 2.0 * end:
        dash = None if end > 0.0 and length <= 2.0 * end else style.dash
        width = style.end_width_mm if end > 0.0 and length <= 2.0 * end else style.width_mm
        return (((a, b), width, dash),)
    ux, uy = dx / length, dy / length
    a2 = (ax + ux * end, ay + uy * end)
    b2 = (bx - ux * end, by - uy * end)
    return (
        ((a, a2), style.end_width_mm, None),
        ((a2, b2), style.width_mm, style.dash),
        ((b2, b), style.end_width_mm, None),
    )


def cutting_plane_geometry(view):
    """Sheet-mm chain line on the parent view, or ``None``.

    The line is drawn where the plane is edge-on, through the
    projected plane point and a little past that view's outline. The
    arrows point in the section's viewing direction, with the letter
    at each arrow. A plane that cannot be placed draws nothing;
    ``check()`` then reports the caption with no line.
    """
    letter = view.plane_letter() if hasattr(view, 'plane_letter') else None
    if not letter:
        return None
    try:
        normal = _unit(view.cutting_plane_normal)
        look_section = _unit(view.effective_look_dir)
        point = tuple(float(c) for c in view.cutting_plane_point)
        if normal is None or look_section is None:
            return None
        for parent in _edge_on_parents(view, normal):
            geom = _line_on_parent(
                view, parent, point, normal, look_section, letter)
            if geom is not None:
                geom['style'] = cutting_plane_style_for(
                    getattr(view, '_sheet', None))
                geom['arrows'] = tuple(geom['segments'][1:])
                return geom
    except (HLRError, HLRUnavailableError, KeyError, ValueError,
            TypeError, AttributeError):
        return None
    return None


def draw_cutting_plane(backend, view) -> None:
    """Draw the chain line, arrow ticks and end letters, or nothing.

    The four backends call this from the section-label pass so the
    line and the caption cannot drift apart.
    """
    geom = cutting_plane_geometry(view)
    if geom is None:
        return
    style = geom['style']
    strokes = _chain_strokes(geom['segments'][0], style)
    ticks = geom['segments'][1:]
    arrow = style.end_width_mm
    kind = type(backend).__name__
    if kind == 'PDFBackend':
        from kenforma.drawing.annotation._pdf_helpers import (
            pdf_draw_line, pdf_draw_text,
        )
        canvas = backend._canvas
        canvas.saveState()
        canvas.setStrokeColorRGB(0, 0, 0)
        for (a, b), width, dash in strokes:
            canvas.setLineWidth(width)
            if dash:
                canvas.setDash([float(part) for part in dash.split()])
            else:
                canvas.setDash([])
            pdf_draw_line(canvas, a, b)
        canvas.setDash([])
        canvas.setLineWidth(arrow)
        for (x0, y0), (x1, y1) in ticks:
            pdf_draw_line(canvas, (x0, y0), (x1, y1))
        canvas.restoreState()
        for x, y, text in geom['texts']:
            pdf_draw_text(canvas, x, y, text, size=3.0, anchor='middle')
        return
    if kind == 'LaTeXBackend':
        _emit_latex_chain(backend, strokes, ticks, geom['texts'], arrow)
        return
    if kind in ('DXFBackend', 'DWGBackend'):
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_polyline, dxf_draw_text,
        )
        for (a, b), width, dash in strokes:
            linetype = style.dxf_linetype if dash else 'Continuous'
            dxf_draw_polyline(backend, [a, b], width_mm=width,
                              linetype=linetype)
        for (a, b) in ticks:
            dxf_draw_polyline(backend, [a, b], width_mm=arrow)
        for x, y, text in geom['texts']:
            dxf_draw_text(backend, x, y, text, size=3.0, anchor='middle')
        return
    from kenforma.drawing.backend._styles import fmt, lettering_em_size
    from kenforma.drawing.backend.svg import _xml_escape

    em = lettering_em_size(3.0)
    for (a, b), width, dash in strokes:
        dashed = f' stroke-dasharray="{dash}"' if dash else ''
        backend.emit_line(
            f'    <line x1="{fmt(a[0])}" y1="{fmt(a[1])}" '
            f'x2="{fmt(b[0])}" y2="{fmt(b[1])}" '
            f'stroke="#000000" stroke-width="{fmt(width)}" fill="none"'
            f'{dashed}/>')
    for (x0, y0), (x1, y1) in ticks:
        backend.emit_line(
            f'    <line x1="{fmt(x0)}" y1="{fmt(y0)}" '
            f'x2="{fmt(x1)}" y2="{fmt(y1)}" '
            f'stroke="#000000" stroke-width="{fmt(arrow)}" fill="none"/>')
    for x, y, text in geom['texts']:
        backend.emit_line(
            f'    <g transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">'
            f'<text x="0" y="0" font-size="{fmt(em)}" '
            f'font-family="{_svg_font()}" text-anchor="middle" '
            f'stroke="none" fill="#000000">{_xml_escape(text)}</text></g>')


def _svg_font() -> str:
    from kenforma.drawing.backend._styles import SHEET_FONT_FAMILY
    return SHEET_FONT_FAMILY


def _emit_latex_chain(backend, strokes, ticks, texts, arrow) -> None:
    from kenforma.drawing.annotation._latex_helpers import (
        dash_pattern, tex_draw_line, tex_draw_text,
    )

    for (a, b), width, dash in strokes:
        tex_draw_line(backend, a, b, width_mm=width, dash=dash_pattern(dash))
    for (x0, y0), (x1, y1) in ticks:
        tex_draw_line(backend, (x0, y0), (x1, y1), width_mm=arrow)
    for x, y, text in texts:
        tex_draw_text(backend, x, y, text, size=3.0, anchor='middle')


def section_caption_findings(drawing) -> list:
    """Letters whose caption and cutting-plane line do not match.

    A caption that names a letter with no plane, and a plane with no
    caption, are each a finding. The item is ``'caption X'`` or
    ``'plane X'``.
    """
    captions = set()
    planes = set()
    for view in getattr(drawing, 'views', ()) or ():
        if not isinstance(view, SectionView):
            continue
        text = view.caption()
        if text.startswith('SECTION ') and '-' in text:
            letter = text.split()[-1].split('-')[0]
            if letter:
                captions.add(letter)
        plane = view.plane_letter()
        if plane:
            # A requested line that cannot be placed is not a plane on
            # the sheet. The caption is then alone, and check() says so.
            if view.caption() and cutting_plane_geometry(view) is None:
                pass
            else:
                planes.add(plane)
    findings = []
    for letter in sorted(captions - planes):
        findings.append(('caption', letter))
    for letter in sorted(planes - captions):
        findings.append(('plane', letter))
    return findings


# ── SectionView ───────────────────────────────────────────────────────────────

@dataclass
class SectionView(OrthographicView):
    """An orthographic projection of a Part with material in front of
    a cutting plane removed, plus hatching on the resulting cut faces.

    Parameters
    ----------
    part
        The Part to section. Inherited from ``OrthographicView``.
    projection
        Standard view name (``'front'``, ``'top'``, etc.) — same as
        ``OrthographicView``. Determines the camera direction.
    cutting_plane_point
        A point on the cutting plane, in **millimetres** in the part's
        world coordinates. Defaults to the origin.

        This is intentionally inconsistent with ``Part.bbox_si()``,
        which returns SI metres. The rule in kenforma:

          - geometry kernel internals (Part feature tree, pint
            quantities): SI metres
          - OCC compound boundary and downstream (drawing, SVG,
            ViewPoint, NamedEdge, SectionView): millimetres

        For users coming from ``bbox_si``: multiply by 1000. For users
        writing literal coordinates against a part of known size: write
        mm directly (a 40 mm block has its centre at y=20.0, not 0.020).
        See ``kenforma/drawing/view/_section_cut.py`` for the canonical
        explanation; the entry point for OCC's mm-internal convention
        is ``kenforma/export/step.py`` around line 739.
    cutting_plane_normal
        Unit vector for the cutting plane normal, in world coordinates.
        Material on the +normal side is REMOVED; material on the
        -normal side is KEPT. Defaults to ``(0, -1, 0)`` — a vertical
        cut matching a front-view section. Front looks along +Y from −Y
        (Andrew, 2026-09-27), so the near side of that view is −Y and
        that is the side this default removes. A caller that passes an
        explicit normal keeps that world direction. (Magnitude is
        normalized internally; non-unit vectors are accepted.)
    hatch_enabled
        Whether to draw hatching on cut faces. Default True. Disable
        for cases where the cutting plane happens to coincide with a
        pre-existing face on the part (rare; see module docstring).
    hatch_angle_deg
        Preferred hatch angle, CCW from horizontal. Default 45°
        (Y14.2 / ISO 128-50 standard). ``_hatching`` picks one
        angle for the whole body from long straight edges; this
        value wins when the body has none (a tube).
    hatch_spacing_mm
        Perpendicular distance between hatching lines, in mm. Default
        2.0 mm. The view's scale does NOT affect hatching density —
        hatching is drawn in drawing-space mm, independent of view
        scale, so a half-scale section gets visually denser hatching
        relative to the geometry (per engineering convention).
    show_beyond_cut
        When True (the default) a full section shows remaining 3D
        edges beyond the cutting plane (ASME Y14.3). When False the
        view draws only the cut-face wires plus hatch; dimensions
        still bind to remaining rims. Saved ``False`` is a
        constructor keyword — an older reader raises ``TypeError``
        rather than silently drawing True (the field is not dropped).
    label
        Cutting-plane identifying letter (``'A'``, ``'B'``, …).
        Names the plane, not the sheet: two views of the same cut
        share a letter. ``None`` (the default) means "assign the next
        unused letter when this view is registered on a ``Drawing``";
        a view that is never registered still captions as A.
    """

    # Cutting-plane geometry. Defaults are a front-view section through
    # the Y=0 plane: Z up, and front on −Y, so the camera stands at −Y
    # and the default normal removes that near side.
    cutting_plane_point:  tuple = (0.0, 0.0, 0.0)
    cutting_plane_normal: tuple = (0.0, -1.0, 0.0)

    # Hatching attributes.
    hatch_enabled:     bool  = True
    hatch_angle_deg:   float = DEFAULT_HATCH_ANGLE_DEG
    hatch_spacing_mm:  float = DEFAULT_HATCH_SPACING_MM

    # Cutting-plane identifying letter. None = not yet named; see
    # ``resolved_letter``. Author-supplied values are normalised in
    # ``__post_init__``.
    label: Optional[str] = None

    # Lead ruling 2026-09-26. An offset or partial section always
    # keeps its cutting-plane line and its lettered caption. ``None``
    # on the two show flags means "follow that rule"; True or False
    # forces one side, which is how a mismatch becomes a check()
    # finding.
    offset: bool = False
    partial: bool = False
    show_caption: Optional[bool] = None
    show_cutting_plane: Optional[bool] = None
    #: Andrew 2026-11-19. Default ON is Y14.3 (remaining edges stay).
    #: Saved False is a constructor keyword; an older reader TypeErrors
    #: rather than defaulting to True.
    show_beyond_cut: bool = True

    # Cached cut-face polylines (in 2D view-frame mm, post-projection).
    # Populated alongside the HLR cache on first access.
    _cut_face_regions_2d: Optional[list] = field(
        default=None, init=False, repr=False, compare=False)
    _cut_face_polylines_2d: Optional[list] = field(
        default=None, repr=False, compare=False,
    )
    _source_cut_face_regions_2d: Optional[list] = field(
        default=None, init=False, repr=False, compare=False)
    _source_cut_face_polylines_2d: Optional[list] = field(
        default=None, init=False, repr=False, compare=False)
    _empty_crop_warned: bool = field(
        default=False, init=False, repr=False, compare=False)

    def __post_init__(self):
        # Defer to OrthographicView's validation (projection name, etc.).
        super().__post_init__()

        # Validate hatching parameters.
        if self.hatch_spacing_mm <= 0:
            raise ValueError(
                f'hatch_spacing_mm must be positive, got {self.hatch_spacing_mm}'
            )

        # Defensive: normalize the cutting plane normal. A zero-length
        # vector is a user mistake we catch here rather than at HLR time.
        nx, ny, nz = self.cutting_plane_normal
        mag_sq = nx * nx + ny * ny + nz * nz
        if mag_sq < 1e-24:
            raise ValueError(
                f'cutting_plane_normal must be non-zero, got '
                f'{self.cutting_plane_normal}'
            )

        if self.label is not None:
            letter = str(self.label).strip().upper()
            if not letter or not letter.isalpha():
                raise ValueError(
                    f'SectionView.label must be letters (A, B, AA, …), '
                    f'got {self.label!r}'
                )
            self.label = letter

    # ── HLR override ─────────────────────────────────────────────────────────

    def hidden_line_data(self) -> HiddenLineData:
        """Project the clipped compound (not the full part) and return
        ``HiddenLineData``. Cached after the first call.

        Pipeline:
          1. Evaluate the part to its OCC compound.
          2. ``clip_compound_to_half_space`` with the cutting plane.
          3. Project the clipped compound via ``_project_compound``.
          4. Restore any cut-face samples HLR missed (see
             ``_align_section_visible_to_cut``). With
             ``show_beyond_cut=False``, remaining edges beyond the
             plane are then dropped.

        Also populates ``_cut_face_polylines_2d`` for the SVG backend's
        hatching pass.
        """
        if self._hidden_line_data is not None:
            self._refresh_break_crop_if_scale_changed()
            return self._hidden_line_data

        if not _occ_available():
            raise HLRUnavailableError(
                'pythonocc-core is required for SectionView projection.\n'
                'Install with: conda install -c conda-forge pythonocc-core'
            )

        # Evaluate the part.
        from kenforma.export.step import FeatureEvaluator
        from kenforma.drawing.view._section_cut import (
            clip_compound_to_half_space,
            identify_cut_faces,
            cut_face_hole_outlines_3d,
            cut_face_outline_3d,
        )
        from kenforma.drawing.view._hidden_line import _project_point
        from OCC.Core.gp import gp_Pnt

        evaluator = FeatureEvaluator(self.part, posed=False)
        try:
            compound, _shapes = evaluator.evaluate()
        except Exception as e:
            raise HLRError(
                f'Feature evaluation failed for part '
                f'{self.part.name!r}: {e}'
            ) from e

        # Clip.
        clipped = clip_compound_to_half_space(
            compound,
            self.cutting_plane_point,
            self.cutting_plane_normal,
        )

        # Identify cut faces *before* projection (we need them as 3D
        # geometry to project their outer wires through the same projector
        # as the HLR run).
        cut_faces = identify_cut_faces(
            clipped,
            self.cutting_plane_point,
            self.cutting_plane_normal,
        )

        # Project each cut face's outer wire through the same projector
        # as HLR. The hatching and the cut outline have to be in one
        # frame. Visible HLR beyond the plane stays (Y14.3); only
        # remaining 3D edges beyond the plane stay (Y14.3).
        from kenforma.drawing.view._hidden_line import projector_for

        projector = projector_for(self.effective_look_dir)

        # The OCC compound is mm-internal (see _section_cut.py module
        # docstring); cut_face_outline_3d returns mm; the HLR projector
        # works in those same compound units. So we pass 3D points
        # straight through with no unit conversion. The resulting 2D
        # points are also in mm in the view's projection frame.
        def project(points_3d):
            return [_project_point(projector, gp_Pnt(x, y, z))
                    for (x, y, z) in points_3d]

        face_polylines: list = []
        face_regions: list = []
        for face in cut_faces:
            polyline_2d_mm = project(cut_face_outline_3d(face))
            if not polyline_2d_mm:
                continue
            face_polylines.append(polyline_2d_mm)
            holes = [project(hole)
                     for hole in cut_face_hole_outlines_3d(face)]
            face_regions.append((polyline_2d_mm,
                                 [h for h in holes if h]))

        data = _align_section_visible_to_cut(
            _clear_hidden_edges(_project_compound(
                self.part, clipped, self.effective_look_dir,
            )),
            face_regions,
            self.effective_look_dir,
            self.cutting_plane_normal,
        )
        if not self.show_beyond_cut:
            data = _restrict_visible_to_cut_wires(data, face_regions)
        self._store_projected(data)

        self._source_cut_face_polylines_2d = face_polylines
        self._source_cut_face_regions_2d = face_regions
        self._apply_hatch_break_crop()
        return self._hidden_line_data

    def _apply_hatch_break_crop(self) -> None:
        """Break and crop stored cut-face hatch so it cannot fill a gap."""
        src_p = self._source_cut_face_polylines_2d
        src_r = self._source_cut_face_regions_2d
        if src_p is None and src_r is None:
            return
        # No break and no crop: keep the source lists (same objects).
        # That identity return is already on main from #3473; it is
        # not a separately named guard. Empty-crop warning runs only
        # on the transform path below.
        if not self._breaks and self._crop is None:
            self._cut_face_polylines_2d = src_p
            self._cut_face_regions_2d = src_r
            return
        from kenforma.drawing.view.break_crop import (
            transform_polylines, transform_regions,
        )

        scale = self.effective_scale
        cut_marks = self._hatch_cut_marks(scale)
        self._cut_face_polylines_2d = transform_polylines(
            src_p or [], self._breaks, self._crop, scale=scale,
            cut_marks=cut_marks)
        self._cut_face_regions_2d = transform_regions(
            src_r or [], self._breaks, self._crop, scale=scale,
            cut_marks=cut_marks)
        self._note_empty_crop()

    def _hatch_cut_marks(self, scale) -> list:
        """Live HLR marks, or one styled fallback from hatch source extents.

        A present HLR cache is known live data: nonempty marks govern
        both representations, and an empty collection stays empty (the
        exact clip) rather than growing a competing wave. Unavailable
        HLR (``None``) is not an empty collection — rebuild marks once
        from the union of hatch polylines and region outers so line and
        filled boundaries share a phase.
        """
        data = self._hidden_line_data
        if data is not None:
            marks = _cut_marks_from_hlr(data)
            if marks:
                return marks
            crop = self._crop
            if crop is not None and crop.kind == 'circle':
                return _exact_circle_cut_marks(crop)
            return marks
        from kenforma.drawing.view.break_crop import (
            _drawn_cut_marks, _local_breaks,
        )

        src = HiddenLineData(
            visible_sharp=_hatch_source_polylines(
                self._source_cut_face_polylines_2d,
                self._source_cut_face_regions_2d,
            )
        )
        src.recompute_bbox()
        local = _local_breaks(self._breaks, scale) if self._breaks else ()
        return _drawn_cut_marks(src, local, self._crop, scale)

    def crop(self, *, rectangle=None, circle=None, style='freehand'):
        """Clip this section. Warn at this call if the crop sits in a hole.

        Evaluates the empty-crop condition here so ``EmptyCropWarning``
        names the author's ``view.crop(...)`` line, not the first
        export. One warning per crop: a later break or re-project
        does not fire again. The crop bbox is restored on every
        re-apply so the view does not vanish after the first warn.
        A new ``crop()`` resets the flag.
        """
        self._empty_crop_warned = False
        super().crop(rectangle=rectangle, circle=circle, style=style)
        if self._hidden_line_data is None:
            try:
                self.hidden_line_data()
            except (HLRError, HLRUnavailableError):
                pass
        self._note_empty_crop()
        return self

    def _note_empty_crop(self) -> None:
        """Warn when a crop sat in a hole and emptied this section.

        Edges-only is not enough: a crop inside a large cut face keeps
        hatch and must stay quiet. The crop profile is unioned into
        the display bbox so the freehand cut-edge and caption land.
        A later re-apply from ``_source_hlr`` builds a fresh
        ``HiddenLineData`` with ``bbox is None``; restore that bbox
        every time. Gate only the warning on ``_empty_crop_warned``.
        """
        crop = self._crop
        if crop is None:
            return
        data = self._hidden_line_data
        if data is not None and (data.all_visible() or data.all_hidden()):
            return
        regions = self._cut_face_regions_2d
        if regions:
            return
        if data is None:
            # No projected edges to inspect. Only "inside a hole" when
            # the plane hit a holed cut face and the crop emptied it.
            if regions is None or not self._source_cut_has_a_hole():
                return
        if data is not None:
            crop_box = _crop_profile_bbox(crop)
            if data.bbox is None:
                data.bbox = crop_box
            else:
                data.bbox = _union_bbox(data.bbox, crop_box)
        if self._empty_crop_warned:
            return
        self._empty_crop_warned = True
        warnings.warn(
            _empty_crop_message(self, crop),
            EmptyCropWarning,
            stacklevel=_empty_crop_stacklevel(),
        )

    def _source_cut_has_a_hole(self) -> bool:
        for item in self._source_cut_face_regions_2d or ():
            if (
                isinstance(item, (list, tuple))
                and len(item) == 2
                and item[1]
            ):
                return True
        return False

    def _reapply_break_crop(self) -> None:
        super()._reapply_break_crop()
        self._apply_hatch_break_crop()

    # ── Cut-face polyline accessor (for SVG backend's hatching pass) ─────────

    def cut_face_polylines_2d(self) -> list:
        """Return a list of 2D polylines (one per cut face), in mm, in
        the view's projection frame.

        Each polyline is a list of ``(u, v)`` tuples representing the
        outer wire of a face on the cutting plane after projection
        through the view's HLR projector. The polylines are
        implicitly-closed (the trailing vertex equals the first).

        Triggers HLR on first call (caches result on the view). Used
        by the SVG backend to drive the hatching generator.

        Returns
        -------
        list of list of ``(u, v)``
            Empty list if no cut faces were identified (degenerate
            cut, or a cut that doesn't actually intersect the part).
        """
        if self._cut_face_polylines_2d is None:
            # Trigger HLR side-effect.
            self.hidden_line_data()
        return list(self._cut_face_polylines_2d or [])

    def cut_face_regions_2d(self) -> list:
        """``[(outer, [hole, ...]), ...]`` — what the hatchers want.

        ``cut_face_polylines_2d`` above gives the boundaries alone and
        keeps its old contract, because a caller asking "where is the
        cut face" does not want to unpack a region. A caller that is
        going to *fill* one does: a hole is not material, and hatching
        it says the part is solid there.
        """
        if self._cut_face_regions_2d is None:
            self.hidden_line_data()
        regions = list(self._cut_face_regions_2d or [])
        from kenforma.drawing.view._hatching import bind_body_hatch_angle
        src = self._source_cut_face_regions_2d
        bind_body_hatch_angle(
            regions, self.hatch_angle_deg,
            angle_regions=src if src is not None else regions)
        return regions

    # ── Cutting-plane label (SECTION A-A) ────────────────────────────────────

    def resolved_letter(self) -> str:
        """The letter that lands on the sheet.

        Author-supplied ``label`` wins. ``Drawing.view()`` stamps the
        next free letter when the author left it unset and the
        section is one that shows a caption. A view that is never
        registered still captions as A when a caption is required.
        """
        return self.label if self.label else 'A'

    def _obvious_axial_section(self) -> bool:
        """One full section through a revolve axis. No line, no caption.

        Lead ruling 2026-09-26. More than one section, an offset or
        partial cut, or a plane that misses the axis all keep the
        line and the lettered caption together.
        """
        if self.offset or self.partial:
            return False
        if not getattr(self, '_axial_full', False):
            host = getattr(self, '_host_views', None)
            if not host:
                return False
            sections = [v for v in host if isinstance(v, SectionView)]
            if len(sections) != 1 or sections[0] is not self:
                return False
            if not _plane_through_revolve_axis(self):
                return False
        else:
            host = getattr(self, '_host_views', None)
            if host:
                sections = [v for v in host if isinstance(v, SectionView)]
                if len(sections) != 1:
                    return False
        return True

    def plane_and_caption_shown(self) -> tuple:
        """``(plane, caption)`` as they will be drawn.

        The automatic rule shows both or neither. An explicit
        ``show_cutting_plane`` / ``show_caption`` overrides one side
        so a mismatch is visible to ``check()``.
        """
        auto = not self._obvious_axial_section()
        plane = auto if self.show_cutting_plane is None else bool(
            self.show_cutting_plane)
        caption = auto if self.show_caption is None else bool(self.show_caption)
        return plane, caption

    def caption(self) -> str:
        """``SECTION A-A`` when a caption is shown, else ``''``.

        A bare ``SECTION`` is not a caption. The letter and the
        cutting-plane line appear together or not at all.
        """
        _plane, show = self.plane_and_caption_shown()
        if not show:
            return ''
        return section_caption(self.resolved_letter())

    def scale_caption(self) -> str | None:
        """``SCALE 2:1`` when this view is not at the sheet scale.

        ``None`` when the section draws no caption, or when it is
        drawn at the sheet scale.
        """
        if not self.caption():
            return None
        from kenforma.drawing.layout.lead_rulings import view_scale_caption
        return view_scale_caption(self)

    def plane_letter(self) -> Optional[str]:
        """The letter on the cutting-plane line, or ``None``."""
        show, _caption = self.plane_and_caption_shown()
        if not show:
            return None
        return self.resolved_letter()

    def label_sheet_xy(self) -> Optional[tuple]:
        """Sheet-mm position of the caption baseline centre.

        Centered under the projected geometry, ``SECTION_LABEL_GAP_MM``
        below the bbox's bottom edge. ``None`` when the view has no
        geometry to sit under — the same case ``render_view`` already
        bails on.
        """
        data = self.hidden_line_data()
        if data.bbox is None:
            return None
        xmin, ymin, xmax, _ymax = data.bbox
        sx, sy = self.to_sheet(((xmin + xmax) / 2.0, ymin))
        return (sx, sy - SECTION_LABEL_GAP_MM)

    def label_draw_args(self) -> Optional[tuple]:
        """``(sheet_x, sheet_y, caption, font_mm)`` for the four backends.

        ``None`` when this section draws no caption. A single full
        section through the axis is that case.

        Geometry lives here so SVG / PDF / LaTeX / DXF cannot drift on
        the string or the placement. Each backend only emits.
        """
        text = self.caption()
        if not text:
            return None
        xy = self.label_sheet_xy()
        if xy is None:
            return None
        return (xy[0], xy[1], text, SECTION_LABEL_FONT_MM)
