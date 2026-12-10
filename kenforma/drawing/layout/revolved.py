"""
kenforma.drawing.layout.revolved
================================
Default sheet for a revolved part.

A revolve is detected from the feature tree (``kind == 'revolve'``),
not from an example name. The axis is the feature's ``axis_point``
(metres, converted here) and ``axis_dir``.

The sheet is a profile view — a section through the axis when the
part has an interior (a hollow revolve, or any cut) — and an end-on
view. Both are placed by the same fitter ``standard_layout`` uses,
with room around the geometry for dimensions, clear of the title
block. Every view whose axis is in-plane gets a centreline; every
view where the axis is end-on gets a centre mark.

:func:`plan_revolved_views` returns the two views without registering
them, so a sheet can hand each one to ``drawing.view`` under a named
``pos``. :func:`layout_revolved_part` registers them itself.
"""

from __future__ import annotations

import math

from kenforma.drawing.annotation.centerline import Centerline
from kenforma.drawing.layout.auto import (
    M_TO_MM,
    VIEW_GAP_MM,
    _fit_cluster,
    _projected_extent,
    _raise_if_unfittable,
)
from kenforma.drawing.layout.lead_rulings import DIMENSION_MARGINS
from kenforma.drawing.view.orthographic import (
    PROJECTION_DIRECTIONS,
    OrthographicView,
)
from kenforma.drawing.view.section import SectionView

#: Sheet millimetres reserved around the fitted views, after the scale
#: is chosen. The number is ``DIMENSION_MARGINS.first_line_mm`` (Lead
#: ruling 2026-09-26). It is not added to the model extents.
DIMENSION_MARGIN_MM: float = DIMENSION_MARGINS.first_line_mm

#: |axis · look| below this is in-plane (centreline). Above the
#: complement is end-on (centre mark).
_IN_PLANE = 0.15
_END_ON = 0.99

_INTERIOR_KINDS = frozenset({
    'cut_extrude', 'cut_sweep', 'cut_revolve', 'shell',
})


def _unit(vector) -> tuple:
    comps = tuple(float(c) for c in vector)
    mag = math.sqrt(sum(c * c for c in comps))
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return tuple(c / mag for c in comps)


def _dot(a, b) -> float:
    return abs(sum(x * y for x, y in zip(a, b)))


def revolve_axes(part) -> list:
    """One dict per revolve feature: name, hollow, point_mm, direction."""
    axes = []
    for node in getattr(part, 'features', []) or []:
        if getattr(node, 'kind', None) != 'revolve':
            continue
        if getattr(node, 'suppressed', False):
            continue
        params = getattr(node, 'params', None) or {}
        point = params.get('axis_point') or (0.0, 0.0, 0.0)
        direction = _unit(params.get('axis_dir') or (0.0, 0.0, 1.0))
        axes.append({
            'name': getattr(node, 'name', 'revolve'),
            'hollow': bool(params.get('hollow', False)),
            'point_mm': tuple(float(c) * M_TO_MM for c in point),
            'direction': direction,
        })
    return axes


def part_is_revolved(part) -> bool:
    """True when the feature tree contains a revolve."""
    return bool(revolve_axes(part))


def part_has_hidden_interior(part) -> bool:
    """True when a bore or other cut would be hidden in an outside view."""
    for node in getattr(part, 'features', []) or []:
        if getattr(node, 'suppressed', False):
            continue
        kind = getattr(node, 'kind', None)
        params = getattr(node, 'params', None) or {}
        if kind == 'revolve' and params.get('hollow'):
            return True
        if kind in _INTERIOR_KINDS:
            return True
    return False


def _unique_axes(part) -> list:
    """Revolve axes, opposite directions of one line counted once."""
    unique = []
    for axis in revolve_axes(part):
        direction = axis['direction']
        point = axis['point_mm']
        duplicate = False
        for prior in unique:
            same_dir = _dot(direction, prior['direction']) > 0.999
            if not same_dir:
                continue
            # Distance from this point to the prior axis line.
            delta = tuple(point[i] - prior['point_mm'][i] for i in range(3))
            along = sum(delta[i] * prior['direction'][i] for i in range(3))
            radial = math.sqrt(sum(
                (delta[i] - along * prior['direction'][i]) ** 2
                for i in range(3)
            ))
            if radial < 0.05:
                duplicate = True
                break
        if not duplicate:
            unique.append(axis)
    return unique


def _profile_and_end(direction) -> tuple:
    """``(in-plane projection, end-on projection)`` for an axis."""
    best_in, best_in_dot = 'front', 1.0
    best_end, best_end_dot = 'top', 0.0
    for name, look in PROJECTION_DIRECTIONS.items():
        if name == 'iso':
            continue
        dot = _dot(direction, look)
        if dot < best_in_dot:
            best_in, best_in_dot = name, dot
        if dot > best_end_dot:
            best_end, best_end_dot = name, dot
    return best_in, best_end


def add_revolve_centerlines(drawing, views, part) -> list:
    """Centreline or centre mark on each view, for each distinct axis.

    Returns the annotations it added. A view that is neither in-plane
    nor end-on (an iso) is left alone.
    """
    added = []
    for axis in _unique_axes(part):
        for view in views:
            look = view.effective_look_dir
            dot = _dot(axis['direction'], look)
            if dot >= _END_ON:
                kind = 'mark'
            elif dot <= _IN_PLANE:
                kind = 'line'
            else:
                continue
            mark = Centerline(
                view=view,
                origin_mm=axis['point_mm'],
                direction=axis['direction'],
                kind=kind,
            )
            drawing.annotate(mark)
            added.append(mark)
    return added


def _open_dimension_gap(sheet, profile_pos, end_pos, scale,
                        pw, ph, ew, eh) -> tuple:
    """Separate the two views, in sheet mm, after the scale is known.

    ``2 * first_line + 2 * stack`` holds two dimension lines between
    the views (Lead ruling 2026-09-26). Returns the fitted positions
    unchanged when the extra separation would cross the sheet margin
    or the title block.
    """
    from kenforma.drawing.layout.auto import MARGIN_MM
    from kenforma.drawing.layout.sheet_format import format_margin_mm
    from kenforma.drawing.layout.title_block import TITLE_BLOCK_HEIGHT_MM

    needed = (
        2.0 * DIMENSION_MARGINS.first_line_mm
        + 2.0 * DIMENSION_MARGINS.stack_mm
    )
    stacked = abs(profile_pos[0] - end_pos[0]) <= abs(
        profile_pos[1] - end_pos[1])
    if stacked:
        current = abs(end_pos[1] - profile_pos[1]) - scale * (ph + eh) / 2.0
        axis = 1
    else:
        current = abs(end_pos[0] - profile_pos[0]) - scale * (pw + ew) / 2.0
        axis = 0
    delta = needed - current
    if delta <= 1e-6:
        return profile_pos, end_pos
    sign = 1.0 if end_pos[axis] >= profile_pos[axis] else -1.0
    shifted = list(end_pos)
    shifted[axis] = end_pos[axis] + sign * delta
    end_try = (shifted[0], shifted[1])
    lo = MARGIN_MM
    hi_x = sheet.width_mm - MARGIN_MM
    hi_y = sheet.height_mm - MARGIN_MM
    tb_top = TITLE_BLOCK_HEIGHT_MM + format_margin_mm(sheet)
    boxes = (
        (profile_pos[0] - scale * pw / 2.0, profile_pos[1] - scale * ph / 2.0,
         profile_pos[0] + scale * pw / 2.0, profile_pos[1] + scale * ph / 2.0),
        (end_try[0] - scale * ew / 2.0, end_try[1] - scale * eh / 2.0,
         end_try[0] + scale * ew / 2.0, end_try[1] + scale * eh / 2.0),
    )
    for x0, y0, x1, y1 in boxes:
        if x0 < lo or y0 < tb_top or x1 > hi_x or y1 > hi_y:
            return profile_pos, end_pos
    return profile_pos, end_try


def _end_view_offset(profile_name, end_name, pw, ph, ew, eh, gap) -> tuple:
    """``(x, y)`` of the end-on view when the profile sits at the origin.

    Third angle. ``right`` goes to the right of the profile, ``left``
    to the left, ``top`` above, ``bottom`` below. A Y-axis revolve's
    profile is ``top`` and its end view is ``front``; the profile goes
    above, so the end view sits below it. Side-by-side views share y.
    Stacked views share x.
    """
    if {profile_name, end_name} == {'top', 'front'} and profile_name == 'top':
        return (0.0, -(ph / 2.0 + gap + eh / 2.0))
    if end_name == 'right':
        return (pw / 2.0 + gap + ew / 2.0, 0.0)
    if end_name == 'left':
        return (-(pw / 2.0 + gap + ew / 2.0), 0.0)
    if end_name == 'top':
        return (0.0, ph / 2.0 + gap + eh / 2.0)
    if end_name == 'bottom':
        return (0.0, -(ph / 2.0 + gap + eh / 2.0))
    return (0.0, ph / 2.0 + gap + eh / 2.0)


def plan_revolved_views(part, sheet) -> tuple:
    """``(profile, end_on)`` for a revolved part, placed and not registered.

    ``profile`` is a ``SectionView`` through the axis when the part
    has an interior feature, otherwise an outside view of the same
    projection. ``end_on`` is the view in which the axis is a point.
    Callers that want them on a drawing use :func:`layout_revolved_part`,
    or register the views themselves (a ``.kendraw`` does that so a
    view drag has a ``pos`` to rewrite).
    """
    axes = _unique_axes(part)
    if not axes:
        raise ValueError(
            'plan_revolved_views needs a part with a revolve feature.'
        )
    # The solid revolve, not the bore, names the axis.
    axis = next((item for item in axes if not item['hollow']), axes[0])
    profile_name, end_name = _profile_and_end(axis['direction'])

    ((xmin, ymin, zmin), (xmax, ymax, zmax)) = part._unposed_bbox_si()
    bbox_mm = (
        xmin * M_TO_MM, ymin * M_TO_MM, zmin * M_TO_MM,
        xmax * M_TO_MM, ymax * M_TO_MM, zmax * M_TO_MM,
    )
    pw, ph = _projected_extent(bbox_mm, profile_name)
    ew, eh = _projected_extent(bbox_mm, end_name)
    ex, ey = _end_view_offset(
        profile_name, end_name, pw, ph, ew, eh, VIEW_GAP_MM,
    )
    # Recentre the cluster on its own bbox.
    xs = (0.0, ex)
    ys = (0.0, ey)
    ws = (pw, ew)
    hs = (ph, eh)
    xmin_c = min(x - w / 2.0 for x, w in zip(xs, ws))
    xmax_c = max(x + w / 2.0 for x, w in zip(xs, ws))
    ymin_c = min(y - h / 2.0 for y, h in zip(ys, hs))
    ymax_c = max(y + h / 2.0 for y, h in zip(ys, hs))
    cx_shift = (xmin_c + xmax_c) / 2.0
    cy_shift = (ymin_c + ymax_c) / 2.0
    px, py = -cx_shift, -cy_shift
    ex, ey = ex - cx_shift, ey - cy_shift

    specs = [
        {'proj': profile_name, 'ox': px, 'oy': py, 'w': pw, 'h': ph},
        {'proj': end_name, 'ox': ex, 'oy': ey, 'w': ew, 'h': eh},
    ]
    scale, cx, cy = _fit_cluster(
        sheet, specs, sheet_pad_mm=DIMENSION_MARGIN_MM,
    )
    _raise_if_unfittable(
        scale, sheet,
        [(profile_name, pw, ph), (end_name, ew, eh)],
    )
    profile_pos = (cx + scale * px, cy + scale * py)
    end_pos = (cx + scale * ex, cy + scale * ey)
    # The model gap is VIEW_GAP_MM before the scale is chosen, so a
    # 1:2 sheet only has 5 mm between the views. Dimension lines are
    # sheet millimetres and come after that choice: two of them, each
    # first_line_mm clear of a view and stack_mm apart, need the gap
    # below. A pair that would leave the sheet keeps the fitted gap.
    profile_pos, end_pos = _open_dimension_gap(
        sheet, profile_pos, end_pos, scale, pw, ph, ew, eh,
    )

    if part_has_hidden_interior(part):
        look = PROJECTION_DIRECTIONS[profile_name]
        profile = SectionView(
            part=part,
            projection=profile_name,
            cutting_plane_point=axis['point_mm'],
            cutting_plane_normal=tuple(-c for c in look),
            label=None,
            pos=profile_pos,
            scale=scale,
        )
        # One full section through the axis: no cutting-plane line and
        # no caption (Lead ruling 2026-09-26). A second section, an
        # offset or partial cut, or a plane that misses the axis
        # brings both back together.
        profile.offset = False
        profile.partial = False
        profile._axial_full = True
    else:
        profile = OrthographicView(
            part=part, projection=profile_name,
            pos=profile_pos, scale=scale,
        )
    end_on = OrthographicView(
        part=part, projection=end_name,
        pos=end_pos, scale=scale,
    )
    return profile, end_on


def layout_revolved_part(drawing, part=None) -> tuple:
    """Place the default revolved sheet and return ``(profile, end_on)``.

    Both views are registered on ``drawing``. Centrelines are annotated.
    """
    from kenforma.drawing.layout.auto import _resolve_part

    part = _resolve_part(drawing, part)
    profile, end_on = plan_revolved_views(part, drawing.sheet)
    drawing.view(profile)
    drawing.view(end_on)
    add_revolve_centerlines(drawing, (profile, end_on), part)
    return profile, end_on
