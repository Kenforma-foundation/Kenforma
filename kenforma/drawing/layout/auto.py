"""
kenforma.drawing.layout.auto
============================
Auto-layout for multi-view drawings — Phase D3 Thread B, Commit B1.

Given a ``Drawing`` and a layout name (``'front_only'``, ``'two_view'``,
``'three_view'``, ``'iso_with_front'``), compute view positions on the
sheet from the part's 3D bbox, register the resulting ``OrthographicView``
instances on the drawing, and return them in a documented order.

Auto-scale fallback (R-B3 in the D3 design doc)
-----------------------------------------------
If the views don't fit at 1:1 within the sheet's usable area (sheet
minus 10 mm margins on all four sides, minus the title-block
reservation in the lower-right), this module computes a uniform
``scale`` < 1 that does fit and applies it to every view it creates.
If even at the smallest useful scale (0.05) the views still wouldn't
fit, ``standard_layout`` raises ``LayoutError`` with a clear message.

The user can still override any view's position post-hoc via the new
``View.move_to(x, y)`` method on the ``View`` ABC.

Coordinate conventions
----------------------
The drawing pipeline works in **millimetres throughout**. ``Part.bbox_si()``
returns metres; this module converts at the boundary. Sheet coordinates
are mm with lower-left origin, Y up — the engineering convention shared
by ``OrthographicView.pos`` and the SVG/PDF backends.

``view.pos`` is the **sheet position where the projected geometry's
bbox centre lands** (per ``SVGBackend.render_view``'s docstring) — the
view group is translated to ``pos`` and the geometry inside it is
centred there. This module computes the centre position for each view
accordingly.

Caveat: ``Part.bbox_si`` is analytic and approximate — patterns aren't
expanded, revolves around non-Z axes slightly over-estimate the axial
extent. That's fine for sheet positioning (we want margin anyway); for
tight bbox needs one would reach for ``BRepBndLib`` on the OCC compound.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from kenforma.drawing.layout.title_block import (
    TITLE_BLOCK_HEIGHT_MM as TITLE_BLOCK_H_MM,
    TITLE_BLOCK_WIDTH_MM as TITLE_BLOCK_W_MM,
)
from kenforma.drawing.view.orthographic import OrthographicView

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing
    from kenforma.part import Part


# ── Constants ─────────────────────────────────────────────────────────────────

#: Margin on all four sides of the sheet, in mm. Views are placed so
#: that their projected bboxes stay inside ``[MARGIN, width-MARGIN] ×
#: [MARGIN, height-MARGIN]``.
MARGIN_MM: float = 10.0

#: Title-block reservation: width × height in mm, anchored to the
#: lower-right corner. The shared layout numbers, so a taller block
#: cannot leave views overlapping a keep-out that is still 50 mm.

#: Gap between adjacent views in a multi-view layout, in mm. Y14.3
#: third-angle convention asks for "≥10 mm" — we use exactly 10 mm so
#: layouts are deterministic.
VIEW_GAP_MM: float = 10.0

#: Conversion from SI metres to mm. ``bbox_si`` returns metres; the
#: drawing pipeline works in mm.
M_TO_MM: float = 1000.0

#: Minimum auto-scale we'll attempt before declaring the part can't
#: be drawn on this sheet. 0.05 means 20× shrink — the smallest scale
#: that still produces a readable view.
MIN_AUTO_SCALE: float = 0.05

#: Iso extent constants. The named iso look is now (−1,+1,−1)/√3
#: (Andrew, 2026-09-27: the 2026-09-07 look rotated 180° about Z).
#: These two numbers size the view from the bbox corners:
#:     u = (x - y) · cos(30°)
#:     v = z - (x + y) · sin(30°)
#: A 180° turn about Z negates u and reflects the (x+y) term of v, so
#: the width and the height — the only thing this helper returns — do
#: not change. The constants stay.
_COS30: float = 0.8660254037844387      # cos(30°) ≈ √3/2
_SIN30: float = 0.5                     # sin(30°) = 1/2


# ── Public API ────────────────────────────────────────────────────────────────

SUPPORTED_LAYOUTS: tuple = (
    'front_only',
    'two_view',
    'three_view',
    'iso_with_front',
)


class LayoutError(ValueError):
    """The part can't be laid out on the given sheet with the chosen
    layout. Usually means the part is enormous relative to the sheet
    even at the minimum auto-scale, or no part was supplied.
    """


def standard_layout(drawing: 'Drawing', name: str, part: 'Part' = None) -> tuple:
    """Apply a named auto-layout. Returns the views it created.

    The created views are registered on the drawing via ``drawing.view(...)``
    in the order they appear in the return tuple. The caller can keep
    references to them for ``view.endpoint(...)`` calls or for post-hoc
    ``move_to(x, y)`` adjustment.

    Parameters
    ----------
    drawing
        The ``Drawing`` to attach the views to. Its ``sheet`` provides
        the canvas dimensions used for layout.
    name
        Layout identifier. One of:

        - ``'front_only'``     — single front view, centred in the usable
          area. Returns ``(front,)``. A part with a revolve feature
          gets the revolved default instead (profile, sectioned when
          an interior would otherwise be hidden, plus the end-on
          view, with a centreline or centre mark). That path returns
          the pair.
        - ``'two_view'``       — front + right, sharing the vertical Y
          axis (per Y14.3 third-angle). Returns ``(front, right)``.
        - ``'three_view'``     — top + front + right per Y14.3 third-angle.
          Top sits directly above front (sharing the X axis); right sits
          directly to the right of front (sharing the Y axis). Returns
          ``(top, front, right)``.
        - ``'iso_with_front'`` — iso in the upper-right, front in the
          lower-left. Returns ``(iso, front)``.
    part
        The part to project. If ``None`` and ``drawing.part_refs`` has
        exactly one entry, that part is used. Otherwise must be given
        explicitly.

    Returns
    -------
    tuple of ``OrthographicView``
        The created views, in the documented order for ``name``.

    Raises
    ------
    LayoutError
        ``name`` isn't a supported layout; or ``part`` is ambiguous /
        missing; or the part won't fit even at the minimum auto-scale.
    """
    if name not in SUPPORTED_LAYOUTS:
        raise LayoutError(
            f'Unknown layout name {name!r}. '
            f'Supported: {sorted(SUPPORTED_LAYOUTS)}.'
        )

    part = _resolve_part(drawing, part)

    # A revolved part's default sheet is a profile (sectioned when the
    # bore would otherwise be hidden) plus the end-on view, with
    # centrelines. Other named layouts keep their own view set and
    # only gain the centrelines.
    from kenforma.drawing.layout.revolved import (
        add_revolve_centerlines,
        layout_revolved_part,
        part_is_revolved,
    )
    if name == 'front_only' and part_is_revolved(part):
        return layout_revolved_part(drawing, part)

    # bbox in mm. Note: bbox_si returns metres; convert at this boundary
    # (the auto-layout module's job, per work-side guidance — no separate
    # mm-aware accessor on Part).
    ((xmin, ymin, zmin), (xmax, ymax, zmax)) = part._unposed_bbox_si()
    bbox_mm = (
        xmin * M_TO_MM, ymin * M_TO_MM, zmin * M_TO_MM,
        xmax * M_TO_MM, ymax * M_TO_MM, zmax * M_TO_MM,
    )

    sheet = drawing.sheet

    # Dispatch
    if name == 'front_only':
        views = _layout_front_only(sheet, part, bbox_mm)
    elif name == 'two_view':
        views = _layout_two_view(sheet, part, bbox_mm)
    elif name == 'three_view':
        views = _layout_three_view(sheet, part, bbox_mm)
    elif name == 'iso_with_front':
        views = _layout_iso_with_front(sheet, part, bbox_mm)
    else:                                       # pragma: no cover — guarded above
        raise LayoutError(f'Unhandled layout {name!r}')

    # Register on the drawing in return-tuple order
    for v in views:
        drawing.view(v)

    if part_is_revolved(part):
        add_revolve_centerlines(drawing, views, part)

    return views


# ── Part resolution ───────────────────────────────────────────────────────────

def _resolve_part(drawing: 'Drawing', part) -> 'Part':
    """Pick the part to lay out — explicit argument wins, otherwise infer
    from ``drawing.part_refs`` if unambiguous."""
    if part is not None:
        return part
    refs = drawing.part_refs
    if len(refs) == 1:
        # PartRef has a .part attribute (D2's loader stashes the loaded
        # Part there). Older test code may have passed a Part directly.
        ref = refs[0]
        return getattr(ref, 'part', ref)
    if len(refs) == 0:
        raise LayoutError(
            'standard_layout(drawing, name) needs a Part. The drawing '
            "has no part refs and no `part=...` argument was given."
        )
    raise LayoutError(
        f'standard_layout(drawing, name) needs an explicit `part=...` '
        f'when the drawing has multiple part refs (got {len(refs)}). '
        f'Pass the part you want to lay out as the third argument.'
    )


# ── Projected-extent helpers ──────────────────────────────────────────────────

def _projected_extent(bbox_mm: tuple, projection: str) -> tuple:
    """Return ``(width_mm, height_mm)`` for projecting a 3D bbox via the
    given canonical projection.

    Convention (matches ``PROJECTION_DIRECTIONS`` in orthographic.py —
    Z up, front on −Y). A 180° turn about Z swaps which side a name
    shows and does not change these extents:

    - ``front``  / ``back``   → width = dx, height = dz
    - ``top``    / ``bottom`` → width = dx, height = dy
    - ``right``  / ``left``   → width = dy, height = dz
    - ``iso``                 → iso projection of all 8 corners, take extent

    The orthographic extents are exact for an axis-aligned bbox (they're
    the dx/dy/dz extents of the bbox itself). The iso extent is the
    bbox of the 8 corners after the canonical iso projection — exact
    for the bbox-as-box, conservative for the actual part inside.
    """
    xmin, ymin, zmin, xmax, ymax, zmax = bbox_mm
    dx = xmax - xmin
    dy = ymax - ymin
    dz = zmax - zmin

    if projection in ('front', 'back'):
        return (dx, dz)
    if projection in ('top', 'bottom'):
        return (dx, dy)
    if projection in ('right', 'left'):
        return (dy, dz)
    if projection == 'iso':
        # Canonical isometric of all 8 corners; return the (u, v) extents.
        u_vals = []
        v_vals = []
        for x in (xmin, xmax):
            for y in (ymin, ymax):
                for z in (zmin, zmax):
                    u = (x - y) * _COS30
                    v = z - (x + y) * _SIN30
                    u_vals.append(u)
                    v_vals.append(v)
        return (max(u_vals) - min(u_vals), max(v_vals) - min(v_vals))
    raise LayoutError(f'Unknown projection {projection!r} for extent computation')


# ── Usable-area helpers ───────────────────────────────────────────────────────

def _usable_rect(sheet) -> tuple:
    """Return ``(xmin, ymin, xmax, ymax)`` of the sheet area available
    for views — the full sheet minus ``MARGIN_MM`` on all sides.

    This is the rectangle in which a view's *centre* may freely sit;
    the title-block reservation in the lower-right is a separate
    keep-out zone applied in ``_collides_with_title_block``.
    """
    return (
        MARGIN_MM,
        MARGIN_MM,
        sheet.width_mm - MARGIN_MM,
        sheet.height_mm - MARGIN_MM,
    )


def _title_block_keep_out(sheet) -> tuple:
    """Return ``(xmin, ymin, xmax, ymax)`` of the title-block keep-out
    zone — the rectangle inside which a view's bbox must NOT overlap.

    Anchored to the lower-right corner, ``TITLE_BLOCK_W_MM`` ×
    ``TITLE_BLOCK_H_MM`` in size. (The 10 mm margin is already part of
    the usable-rect computation; this rectangle is the title-block
    extents themselves, not inflated.)
    """
    from kenforma.drawing.layout.sheet_format import format_margin_mm
    margin = format_margin_mm(sheet)
    return (
        sheet.width_mm - TITLE_BLOCK_W_MM - margin,
        0.0,
        sheet.width_mm,
        TITLE_BLOCK_H_MM + margin,
    )


def _bbox_overlap(a: tuple, b: tuple) -> bool:
    """Return True if two axis-aligned bboxes overlap. Both are
    ``(xmin, ymin, xmax, ymax)``. Touching edges count as non-overlap
    (strict inequalities)."""
    return (
        a[0] < b[2] and a[2] > b[0] and
        a[1] < b[3] and a[3] > b[1]
    )


# ── Auto-scale machinery ──────────────────────────────────────────────────────

def _fit_cluster(
    sheet,
    view_specs: list,
    *,
    sheet_pad_mm: float = 0.0,
) -> tuple:
    """Find the scale and cluster-centroid position that fits a set of
    views on the sheet.

    Layouts express their geometry as a list of ``view_specs``, each:

      - ``proj``       — projection name (used only for diagnostics)
      - ``ox``, ``oy`` — centre offset from the cluster centroid at
                         scale 1.0, in mm
      - ``w``,  ``h``  — projected width/height at scale 1.0, in mm

    The cluster centroid is the point we anchor everything to. At
    scale ``s``, the rectangle for spec ``i`` is centred at
    ``(cluster_cx + s·ox_i, cluster_cy + s·oy_i)`` with dimensions
    ``(s·w_i, s·h_i)``.

    ``sheet_pad_mm`` shrinks the usable rectangle and grows the title
    block keep-out by that many sheet millimetres, so a dimension
    margin stays a sheet distance after the scale is chosen.

    We want the largest listed scale ≤ 1.0 and a cluster centroid
    ``(cluster_cx, cluster_cy)`` such that every rectangle:
      - sits inside the usable rect (sheet minus 10mm margin)
      - doesn't overlap the title-block keep-out

    Strategy: the cluster's overall bbox at scale ``s`` has width
    ``s·cluster_w`` and height ``s·cluster_h`` (derived from view offsets
    + sizes). Choose ``s`` so the cluster bbox fits inside the "drawable"
    area — usable rect, with the title-block keep-out subtracted as the
    cluster grows tall enough to overlap it.

    Returns ``(s, cluster_cx, cluster_cy)``. If ``s`` < ``MIN_AUTO_SCALE``,
    returns ``(0.0, 0.0, 0.0)`` to signal "won't fit".
    """
    if not view_specs:
        return (1.0, 0.0, 0.0)

    # Cluster bbox at scale 1.0, expressed in offsets from the cluster
    # centroid.
    cluster_xmin = min(spec['ox'] - spec['w'] / 2.0 for spec in view_specs)
    cluster_xmax = max(spec['ox'] + spec['w'] / 2.0 for spec in view_specs)
    cluster_ymin = min(spec['oy'] - spec['h'] / 2.0 for spec in view_specs)
    cluster_ymax = max(spec['oy'] + spec['h'] / 2.0 for spec in view_specs)

    # The cluster's "asymmetry" around its centroid — needed to know
    # where the centroid lands relative to the cluster bbox edges.
    left_extent  = -cluster_xmin       # how far the cluster extends left of centroid
    right_extent =  cluster_xmax       # how far right
    down_extent  = -cluster_ymin       # below
    up_extent    =  cluster_ymax       # above

    usable = _usable_rect(sheet)
    tb     = _title_block_keep_out(sheet)
    pad = float(sheet_pad_mm)
    if pad > 0.0:
        usable = (
            usable[0] + pad, usable[1] + pad,
            usable[2] - pad, usable[3] - pad,
        )
        tb = (tb[0] - pad, tb[1], tb[2], tb[3] + pad)

    def try_fit(s: float) -> tuple:
        """Try to place the s-scaled cluster on the sheet. Return
        ``(cx, cy)`` for the cluster centroid if it fits, else ``None``."""
        scaled_left  = s * left_extent
        scaled_right = s * right_extent
        scaled_down  = s * down_extent
        scaled_up    = s * up_extent

        # Allowable centroid range so the scaled cluster sits inside usable.
        cx_lo = usable[0] + scaled_left
        cx_hi = usable[2] - scaled_right
        cy_lo = usable[1] + scaled_down
        cy_hi = usable[3] - scaled_up

        if cx_lo > cx_hi or cy_lo > cy_hi:
            return None

        # Pick the candidate centroid: prefer the centre of usable,
        # then shift up/left as needed to avoid the title-block keep-out.
        cx = (cx_lo + cx_hi) / 2.0
        cy = (cy_lo + cy_hi) / 2.0

        # Check title-block collision; if hit, try lifting the centroid
        # upward until it clears.
        def hits_tb(cx_, cy_):
            for spec in view_specs:
                rect = (
                    cx_ + s * spec['ox'] - s * spec['w'] / 2.0,
                    cy_ + s * spec['oy'] - s * spec['h'] / 2.0,
                    cx_ + s * spec['ox'] + s * spec['w'] / 2.0,
                    cy_ + s * spec['oy'] + s * spec['h'] / 2.0,
                )
                if _bbox_overlap(rect, tb):
                    return True
            return False

        if not hits_tb(cx, cy):
            return (cx, cy)

        # Try lifting the centroid up to clear the title block. The
        # minimum lift is: distance from current cluster-bottom to
        # title-block-top.
        cluster_bottom = cy + s * cluster_ymin       # at scaled offset
        needed_lift = (tb[3] + VIEW_GAP_MM) - cluster_bottom
        new_cy = cy + needed_lift
        if new_cy > cy_hi:
            # Lift would push us off the top.
            return None
        if not hits_tb(cx, new_cy):
            return (cx, new_cy)

        # As a last try, shift the centroid left to clear the title block
        # horizontally.
        cluster_right = cx + s * cluster_xmax
        needed_shift = cluster_right - (tb[0] - VIEW_GAP_MM)
        new_cx = cx - needed_shift
        if new_cx < cx_lo:
            return None
        if not hits_tb(new_cx, cy):
            return (new_cx, cy)
        return None

    # Largest ISO 5455 scale that fits (Lead ruling 2026-09-26).
    # Inch sheets also allow 1:4 and 1:8. The list is 1:1 and smaller.
    from kenforma.drawing.layout.lead_rulings import scale_choices

    for numerator, denominator in scale_choices(sheet):
        s = numerator / denominator
        if s + 1e-12 < MIN_AUTO_SCALE:
            break
        result = try_fit(s)
        if result is not None:
            return (s, result[0], result[1])
    return (0.0, 0.0, 0.0)


# Backwards-compatible thin wrapper for the original API surface — kept
# so existing tests that only need "what scale fits these placements?"
# can still call it. ``placements`` here are absolute (have ``cx``,
# ``cy``) rather than relative offsets; we internally convert to the
# new view_specs shape by treating the placement centroid as the
# cluster centroid (so offsets are zero except for the cluster bbox
# size).
def _compute_auto_scale(sheet, placements: list) -> float:
    """Older single-pass helper kept for diagnostic tests. Returns just
    the scale; if the placements as given (absolute centres) fit, returns
    1.0, else binary-searches the scale at which the placements (scaled
    in place around their given centres) would fit.

    For new code use ``_fit_cluster`` — it places the centroid as well
    as picking the scale, which is what real layouts need."""
    if not placements:
        return 1.0

    usable = _usable_rect(sheet)
    tb = _title_block_keep_out(sheet)

    def fits(s: float) -> bool:
        for p in placements:
            half_w = p['w'] * s / 2.0
            half_h = p['h'] * s / 2.0
            rect = (
                p['cx'] - half_w, p['cy'] - half_h,
                p['cx'] + half_w, p['cy'] + half_h,
            )
            if (rect[0] < usable[0] or rect[1] < usable[1] or
                    rect[2] > usable[2] or rect[3] > usable[3]):
                return False
            if _bbox_overlap(rect, tb):
                return False
        return True

    from kenforma.drawing.layout.lead_rulings import scale_choices

    for numerator, denominator in scale_choices(sheet):
        s = numerator / denominator
        if s + 1e-12 < MIN_AUTO_SCALE:
            break
        if fits(s):
            return s
    return 0.0


# ── Layout implementations ────────────────────────────────────────────────────

def _layout_front_only(sheet, part, bbox_mm) -> tuple:
    """One view (front), centred in the usable area minus the
    title-block keep-out. Trivial cluster of one view with zero
    offset from the centroid."""
    fw, fh = _projected_extent(bbox_mm, 'front')

    view_specs = [{'proj': 'front', 'ox': 0.0, 'oy': 0.0, 'w': fw, 'h': fh}]
    s, cx, cy = _fit_cluster(sheet, view_specs)
    _raise_if_unfittable(s, sheet, [('front', fw, fh)])

    front = OrthographicView(part=part, projection='front', pos=(cx, cy), scale=s)
    return (front,)


def _layout_two_view(sheet, part, bbox_mm) -> tuple:
    """Front + right, Y14.3 third-angle: right sits to the right of
    front, sharing the vertical Y axis (centres on the same horizontal
    line so heights align)."""
    fw, fh = _projected_extent(bbox_mm, 'front')
    rw, rh = _projected_extent(bbox_mm, 'right')

    # Cluster centroid at the midpoint of (front-centre, right-centre).
    # Distance between centres: fw/2 + gap + rw/2. Front sits to the left,
    # right to the right.
    cluster_w = fw + VIEW_GAP_MM + rw
    front_ox = -cluster_w / 2.0 + fw / 2.0
    right_ox =  cluster_w / 2.0 - rw / 2.0

    view_specs = [
        {'proj': 'front', 'ox': front_ox, 'oy': 0.0, 'w': fw, 'h': fh},
        {'proj': 'right', 'ox': right_ox, 'oy': 0.0, 'w': rw, 'h': rh},
    ]
    s, cx, cy = _fit_cluster(sheet, view_specs)
    _raise_if_unfittable(s, sheet, [('front', fw, fh), ('right', rw, rh)])

    front = OrthographicView(
        part=part, projection='front',
        pos=(cx + s * front_ox, cy), scale=s,
    )
    right = OrthographicView(
        part=part, projection='right',
        pos=(cx + s * right_ox, cy), scale=s,
    )
    return (front, right)


def _layout_three_view(sheet, part, bbox_mm) -> tuple:
    """Top + front + right per Y14.3 third-angle.

    Cluster geometry, with the cluster centroid at the junction of the
    three views (approximately the centre of where the L-shape arms
    meet)::

        ┌─────┐
        │ top │
        └─────┘
        ┌─────┐ ┌──────┐
        │front│ │ right│
        └─────┘ └──────┘

    Constraints (Y14.3 third-angle):
      - top is directly above front (same centre x)
      - right is directly to the right of front (same centre y)
      - gap of VIEW_GAP_MM between adjacent views
    """
    fw, fh = _projected_extent(bbox_mm, 'front')
    tw, th = _projected_extent(bbox_mm, 'top')
    rw, rh = _projected_extent(bbox_mm, 'right')

    # Anchor the cluster on the front view; compute offsets of top and
    # right relative to front. Then shift everyone so the centroid
    # lands at (0,0).
    # Front at (0, 0)
    # Top  at (0, fh/2 + gap + th/2)  — directly above
    # Right at (fw/2 + gap + rw/2, 0) — directly to the right
    fx, fy = 0.0, 0.0
    tx, ty = 0.0, fh / 2.0 + VIEW_GAP_MM + th / 2.0
    rx, ry = fw / 2.0 + VIEW_GAP_MM + rw / 2.0, 0.0

    # Cluster bbox in this frame:
    bx_min = min(fx - fw/2, tx - tw/2, rx - rw/2)
    bx_max = max(fx + fw/2, tx + tw/2, rx + rw/2)
    by_min = min(fy - fh/2, ty - th/2, ry - rh/2)
    by_max = max(fy + fh/2, ty + th/2, ry + rh/2)
    # Centroid of the bbox in this frame:
    cx_in_frame = (bx_min + bx_max) / 2.0
    cy_in_frame = (by_min + by_max) / 2.0
    # Recentre all view offsets so the centroid is at the origin:
    fx -= cx_in_frame; fy -= cy_in_frame
    tx -= cx_in_frame; ty -= cy_in_frame
    rx -= cx_in_frame; ry -= cy_in_frame

    view_specs = [
        {'proj': 'top',   'ox': tx, 'oy': ty, 'w': tw, 'h': th},
        {'proj': 'front', 'ox': fx, 'oy': fy, 'w': fw, 'h': fh},
        {'proj': 'right', 'ox': rx, 'oy': ry, 'w': rw, 'h': rh},
    ]
    s, ccx, ccy = _fit_cluster(sheet, view_specs)
    _raise_if_unfittable(s, sheet,
                        [('top', tw, th), ('front', fw, fh), ('right', rw, rh)])

    top   = OrthographicView(
        part=part, projection='top',
        pos=(ccx + s * tx, ccy + s * ty), scale=s,
    )
    front = OrthographicView(
        part=part, projection='front',
        pos=(ccx + s * fx, ccy + s * fy), scale=s,
    )
    right = OrthographicView(
        part=part, projection='right',
        pos=(ccx + s * rx, ccy + s * ry), scale=s,
    )
    return (top, front, right)


def _layout_iso_with_front(sheet, part, bbox_mm) -> tuple:
    """Iso in the upper-right, front in the lower-left of the usable
    area. The two views occupy diagonal halves of the cluster bbox::

        ┌──────────┐
        │      ┌──┐│
        │      │IS││   iso in upper-right
        │      └──┘│
        │ ┌──┐     │
        │ │FR│     │   front in lower-left
        │ └──┘     │
        └──────────┘
    """
    fw, fh = _projected_extent(bbox_mm, 'front')
    iw, ih = _projected_extent(bbox_mm, 'iso')

    # Pick a comfortable cluster width/height so the two views don't
    # overlap. Both are placed in opposite corners of a notional cluster.
    # Diagonal separation: the gap between them (centre-to-centre)
    # ensures the rectangles don't overlap regardless of the smaller
    # part dimension.
    sep_x = (fw + iw) / 2.0 + VIEW_GAP_MM
    sep_y = (fh + ih) / 2.0 + VIEW_GAP_MM

    # Front in lower-left of cluster, iso in upper-right.
    fx, fy = -sep_x / 2.0, -sep_y / 2.0
    ix, iy =  sep_x / 2.0,  sep_y / 2.0

    view_specs = [
        {'proj': 'iso',   'ox': ix, 'oy': iy, 'w': iw, 'h': ih},
        {'proj': 'front', 'ox': fx, 'oy': fy, 'w': fw, 'h': fh},
    ]
    s, ccx, ccy = _fit_cluster(sheet, view_specs)
    _raise_if_unfittable(s, sheet, [('iso', iw, ih), ('front', fw, fh)])

    iso = OrthographicView(
        part=part, projection='iso',
        pos=(ccx + s * ix, ccy + s * iy), scale=s,
    )
    front = OrthographicView(
        part=part, projection='front',
        pos=(ccx + s * fx, ccy + s * fy), scale=s,
    )
    return (iso, front)


# ── Diagnostics ───────────────────────────────────────────────────────────────

def _raise_if_unfittable(s: float, sheet, view_specs: list) -> None:
    """``_compute_auto_scale`` returns 0.0 to signal "won't fit even at
    the minimum scale"; surface that as a ``LayoutError`` listing the
    offending dimensions."""
    if s > 0.0:
        return
    sizes = ', '.join(
        f'{name}={w:.1f}×{h:.1f} mm' for (name, w, h) in view_specs
    )
    raise LayoutError(
        f'Part does not fit on sheet {sheet.width_mm:.0f}×{sheet.height_mm:.0f} mm '
        f'even at scale {MIN_AUTO_SCALE} (views at 1:1: {sizes}). '
        f'Use a larger sheet, or simplify the part.'
    )
