"""
kenforma.ui.sketch_dimension
============================
The other half of U1 item 3: the dimensions a *sketch* carries, so they
can be drawn in the sketch preview and dragged there.

No Qt import, no OpenCASCADE. The drag itself is
:mod:`kenforma.ui.dimension_drag`, unchanged — this module only says
where a sketch's dimensions are and what they measure, in the shape that
module's :class:`~kenforma.ui.dimension_drag.DimensionBox` already
takes, so ``dimension_at`` and ``DimensionBox.resized_to`` work here
without knowing a sketch from a sheet.

Why this half has no open question
----------------------------------
The sheet half traces a dimension back to a **part in another file**,
and whether a drag may write that file is Andrew's to decide. A sketch
is different: the sketch on screen belongs to the part in the editor, so
the constant it traces to is in the buffer the author is looking at and
the edit lands where a dragged view's does.

Which constraints are dimensions
--------------------------------
:data:`DIMENSIONED_KINDS` — ``length``, ``distance``, ``angle``, and
``radius``. ``length`` and ``radius`` name their geometry in
``ConstraintExpr.lhs``. ``distance`` and ``angle`` keep the second
entity in ``rhs`` (the value lives in ``value``), which is what
``_endpoints_mm`` draws between.

The kernel seat fixed ``ConstraintExpr.__eq__`` so a dimensioned
distance and a two-line angle keep that second entity. Drawing them
is the UI half of that fix (Smart Dimension S2a, U1). An angle is an
arc about the lines' intersection; a distance is the point pair.
Listing kinds rather than accepting anything with a value is still
the right shape.

Units
-----
Sketch coordinates are SI metres; everything here is **millimetres**, to
match what a dimension prints and what ``dimension_drag`` compares
against. One multiplication, in one place — :data:`MM_PER_METRE` — so a
widget that mixes the two has one thing to get wrong rather than three.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.ui._assembly_data import _SUBTEXT as OVERLAY0
from kenforma.ui.dimension_drag import DimensionBox
from kenforma.ui.icon_ink import SUBTEXT0, contrast_ratio
from kenforma.ui.sketch_overlay import _SKETCH_RGBA

#: Sketch coordinates are SI metres. Everything this module hands out is
#: millimetres.
MM_PER_METRE = 1000.0

#: Constraint kinds that are dimensions and can be placed. ``distance``
#: and ``angle`` joined ``length`` and ``radius`` once their second
#: entity survived ``==`` (U1, Smart Dimension S2a).
DIMENSIONED_KINDS = ('length', 'distance', 'angle', 'radius')

#: ``arc_length`` is painted as a reference annotation. It is not a
#: driving Smart Dimension kind, so it stays off the public tuple.
_ARC_LENGTH_KIND = 'arc_length'
_ARC_LENGTH_PREFIX = '⌒'
_ARC_LENGTH_FALLBACK = 'that arc length'
_BOXED_KINDS = DIMENSIONED_KINDS + (_ARC_LENGTH_KIND,)

#: How far off its own geometry a dimension's label sits, in sketch mm,
#: and how far apart two labels on the same geometry sit. Sketches have
#: no ``pos`` for the author to place a dimension with — a sheet does —
#: so this is the whole of the placement, and it is stacked by index so
#: that two dimensions on one line do not land on each other.
LABEL_OFFSET_MM = 8.0

#: On-screen sketch dimensions keep this cap height at every zoom.
#: Placement geometry scales; the glyphs do not (Smart Dimension 3.2).
TEXT_CAP_PX = 11

#: Filled arrowheads, the same proportion as a drawing-sheet dimension.
ARROW_LENGTH_PX = 9.0
ARROW_ASPECT = 3.0

#: Imported tokens. Overlay ``inactive`` is teal for another sketch.
#: Driving / driven ink come from :mod:`kenforma.ui.theme`
#: (``dimension_driving`` / ``dimension_driven``) for #3360.
#: Hover stays the overlay sketch-entity token: theme ``hover`` is
#: the 3D face cyan, not label preselection.
SELECTED_RGBA = _SKETCH_RGBA['selected']
GEOMETRY_RGBA = _SKETCH_RGBA['active']
#: Overlay hover role (SW orange). Theme ``hover`` is 3D-face cyan;
#: this is the same token the overlay uses for entity preselection.
HOVER_RGBA = _SKETCH_RGBA['hover']
#: Live viewport sky. The old Catppuccin ``#11111b`` overstated contrast
#: (#3421). ``set_current_theme`` refreshes this alias.
VIEWPORT_BG = '#13233F'
#: Driven-ink alpha. Opaque sage (#3421 UX r3): 170 blended onto the
#: sky and read as driving (1.02–1.29:1).
REFERENCE_ALPHA = 255
#: Dark ring behind committed dimension text (theme ``edges_shaded``).
HALO_ALPHA = 255


def _rgb(text: str) -> tuple:
    raw = text.lstrip('#')
    return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))


INACTIVE_RGB = _rgb(SUBTEXT0)


def _theme_dimension_rgba():
    from kenforma.ui.theme import current_theme
    t = current_theme()
    return t.rgba8('dimension_driving'), t.rgba8('dimension_driven', REFERENCE_ALPHA)


DRIVING_RGBA, REFERENCE_RGBA = _theme_dimension_rgba()
WARNING_BADGE = '⚠'
LOCK_BADGE = 'lock'

#: View ▸ Sketch Dimensions. Off by default: sitting shows them,
#: exit hides unless the author turns this on.
SKETCH_DIMENSIONS_MENU_LABEL = 'Sketch &Dimensions'
SKETCH_DIMENSIONS_MENU_TOOLTIP = (
    "Keep this sketch's dimensions after Exit Sketch")
SKETCH_DIMENSIONS_PALETTE_TITLE = 'Show sketch dimensions'
SKETCH_DIMENSIONS_VISIBLE_KEY = 'sketchDimensionsVisible'


def preview_text_px(zoom: float = 1.0) -> int:
    """Cap height in pixels. ``zoom`` does not change it."""
    if not math.isfinite(zoom) or zoom <= 0.0:
        return TEXT_CAP_PX
    return TEXT_CAP_PX


def dimension_caption(box) -> str:
    """The text drawn for ``box``. Linear values have no unit suffix.

    Radius carries ``R`` (a circle does too, until ``sk.diameter``
    exists). An angle carries a degree sign. Two decimals for a
    length, one for an angle — the reading sizes in section 3.2.
    A reference dimension is in parentheses (ASME Y14.5 / ISO 129-1).
    """
    kind = getattr(box, 'kind', 'linear')
    if kind == 'radius':
        text = f'R{box.length_mm:.2f}'
    elif kind == _ARC_LENGTH_KIND:
        text = f'{_ARC_LENGTH_PREFIX}{box.length_mm:.2f}'
    elif kind == 'angle':
        text = f'{box.length_mm:.1f}°'
    else:
        text = f'{box.length_mm:.2f}'
    if getattr(box, 'reference', False):
        text = f'({text})'
    if getattr(box, 'warning', False):
        text = f'{text} {WARNING_BADGE}'
    return text


def dimension_has_handles(box) -> bool:
    """False for a reference dimension. It has no drag handles."""
    return not bool(getattr(box, 'reference', False))


def preview_ink_rgba(preview) -> tuple:
    """Pending-preview RGBA. Reference uses the driven theme role."""
    _driving, driven = _theme_dimension_rgba()
    if getattr(preview, 'reference', False):
        return driven
    return SELECTED_RGBA


def committed_ink_rgba(box) -> tuple:
    """Committed-dimension RGBA from ``dimension_driving`` / ``dimension_driven``."""
    driving, driven = _theme_dimension_rgba()
    if getattr(box, 'reference', False):
        return driven
    return driving


def viewport_contrast_background() -> str:
    """The live theme gradient top. Not the retired Catppuccin sky."""
    from kenforma.ui.theme import current_theme
    return current_theme().gradient_top


def sitting_plate_hex(behind: str | None = None) -> str:
    """Edit-Sketch plate: plane tint over ``behind`` (default: faces)."""
    from kenforma.ui.theme import current_theme, tinted_plane_hex
    theme = current_theme()
    return tinted_plane_hex(theme, behind or theme.faces)


def dimension_halo_hex() -> str:
    """1 px text-halo colour (theme ``edges_shaded``)."""
    from kenforma.ui.theme import current_theme
    return current_theme().hex('edges_shaded')


def dimension_halo_rgba(alpha: int = HALO_ALPHA) -> tuple:
    """``dimension_halo_hex`` as RGBA8."""
    from kenforma.ui.theme import current_theme
    return current_theme().rgba8('edges_shaded', alpha)


def ink_contrast_on_viewport(rgba, background: str | None = None) -> float:
    """WCAG contrast of ``rgba`` composited onto the viewport.

    ``background`` defaults to :func:`viewport_contrast_background`
    (``current_theme().gradient_top``), not the retired Catppuccin
    ``#11111b``.
    """
    if background is None:
        background = viewport_contrast_background()
    red, green, blue, alpha = (int(c) for c in rgba[:4])
    weight = max(0.0, min(1.0, alpha / 255.0))
    back = _rgb(background)
    blended = '#%02x%02x%02x' % tuple(
        round(weight * channel + (1.0 - weight) * base)
        for channel, base in zip((red, green, blue), back)
    )
    return contrast_ratio(blended, background)


def drawn_preview(preview) -> tuple:
    """Caption and ink ``paint_dimension_preview`` draws for ``preview``."""
    return str(getattr(preview, 'label', '') or ''), preview_ink_rgba(preview)


def drawn_dimension(box) -> tuple:
    """Caption and ink the sketch preview draws for a committed box."""
    return dimension_caption(box), committed_ink_rgba(box)


def draggable_dimension_boxes(boxes) -> list:
    """Boxes a drag can pick up. Reference dimensions have no handles."""
    return [box for box in boxes if dimension_has_handles(box)]


def _value_mm(value) -> Optional[float]:
    """A constraint's value in millimetres, or None if it has no length.

    None for a bare float as well as for a missing one: strict units are
    the project's rule, and a number with no unit on it could be inches
    as easily as metres.
    """
    try:
        return float(value.to('mm').magnitude)
    except (AttributeError, TypeError, ValueError):
        return None


def _value_deg(value) -> Optional[float]:
    """An angle constraint's value in degrees, or None."""
    try:
        return float(value.to('degree').magnitude)
    except (AttributeError, TypeError, ValueError):
        return None


def _xy_mm(point) -> Optional[tuple]:
    try:
        x, y = float(point.x) * MM_PER_METRE, float(point.y) * MM_PER_METRE
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(x) or not math.isfinite(y):
        return None
    return (x, y)


def _is_line(entity) -> bool:
    return (getattr(entity, 'start', None) is not None
            and getattr(entity, 'end', None) is not None)


def _line_intersection(a0, a1, b0, b1):
    """Intersection of two infinite lines, or None when they are parallel."""
    ax, ay = a0
    bx, by = a1
    cx, cy = b0
    dx, dy = b1
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((cx - ax) * sy - (cy - ay) * sx) / den
    return (ax + t * rx, ay + t * ry)


def _ray_point(origin, toward, radius):
    ox, oy = origin
    tx, ty = toward
    dx, dy = tx - ox, ty - oy
    span = math.hypot(dx, dy)
    if span < 1e-9:
        return (ox + radius, oy)
    return (ox + dx / span * radius, oy + dy / span * radius)


def _endpoints_mm(constraint) -> Optional[tuple]:
    """``(a, b, label, kind, arc_centre)`` in sketch mm, or None.

    A ``length`` is drawn between the line's own ends. A ``distance``
    is drawn between the two points it names. A ``radius`` is drawn
    from the centre outward along +X — a circle has no natural
    direction, so the convention is stated here rather than picked per
    circle. An ``angle`` is an arc about the lines' intersection
    (or about the line's start, measured from +X when there is no
    second line).
    """
    entity = constraint.lhs
    name = str(getattr(entity, 'name', '') or '')
    other = getattr(constraint, 'rhs', None)

    if constraint.kind == 'length':
        start, end = getattr(entity, 'start', None), getattr(entity, 'end', None)
        a, b = _xy_mm(start), _xy_mm(end)
        if a is None or b is None:
            return None
        return (a, b, name or 'that length', 'length', None)

    if constraint.kind == 'distance':
        a, b = _xy_mm(entity), _xy_mm(other)
        if a is None or b is None:
            return None
        label = name or str(getattr(other, 'name', '') or '') or 'that distance'
        return (a, b, label, 'distance', None)

    if constraint.kind == 'radius':
        centre = getattr(entity, 'centre', None) or getattr(entity, 'center', None)
        radius = getattr(entity, 'radius', None)
        c = _xy_mm(centre)
        if c is None or radius is None:
            return None
        try:
            reach = float(radius) * MM_PER_METRE
        except (TypeError, ValueError):
            return None
        return (c, (c[0] + reach, c[1]), name or 'that radius', 'radius', None)

    if constraint.kind == _ARC_LENGTH_KIND:
        return _arc_length_ends(entity, name)

    if constraint.kind == 'angle':
        return _angle_ends(entity, other, name)

    return None


def _arc_length_ends(entity, name):
    """Start, end, and centre of an arc-length dimension, in sketch mm."""
    centre = getattr(entity, 'centre', None) or getattr(entity, 'center', None)
    start = getattr(entity, 'start', None)
    end = getattr(entity, 'end', None)
    c, a, b = _xy_mm(centre), _xy_mm(start), _xy_mm(end)
    if c is None or a is None or b is None:
        return None
    return (a, b, name or _ARC_LENGTH_FALLBACK, _ARC_LENGTH_KIND, c)


def _arc_sweep_deg(entity) -> Optional[float]:
    """Signed sweep of ``entity`` in degrees, or None when it is missing."""
    try:
        sweep = float(entity.sweep_angle)
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(sweep) or sweep == 0.0:
        return None
    return math.degrees(sweep)


def _angle_ends(line, other, name):
    """Arc endpoints for an angle dimension, in sketch mm."""
    start, end = getattr(line, 'start', None), getattr(line, 'end', None)
    a0, a1 = _xy_mm(start), _xy_mm(end)
    if a0 is None or a1 is None:
        return None
    radius = LABEL_OFFSET_MM * 3.0
    if _is_line(other):
        b0 = _xy_mm(other.start)
        b1 = _xy_mm(other.end)
        if b0 is None or b1 is None:
            return None
        centre = _line_intersection(a0, a1, b0, b1)
        if centre is None:
            centre = ((a0[0] + a1[0]) / 2.0, (a0[1] + a1[1]) / 2.0)
        arc_a = _ray_point(centre, a1, radius)
        arc_b = _ray_point(centre, b1, radius)
        label = name or str(getattr(other, 'name', '') or '') or 'that angle'
    else:
        centre = a0
        arc_a = (centre[0] + radius, centre[1])
        arc_b = _ray_point(centre, a1, radius)
        label = name or 'that angle'
    return (arc_a, arc_b, label, 'angle', centre)


def _label_position(a, b, index: int, constraint=None) -> tuple:
    """Where the value is written: ``at=`` offset, else stacked by index."""
    placed = _label_from_at(a, b, constraint)
    if placed is not None:
        return placed
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    span = math.hypot(dx, dy)
    if span < 1e-9:
        return (ax, ay + LABEL_OFFSET_MM)
    ux, uy = dx / span, dy / span
    px, py = -uy, ux                      # left of a→b, consistently
    offset = LABEL_OFFSET_MM * (index + 1)
    return (ax + dx / 2.0 + px * offset, ay + dy / 2.0 + py * offset)


def _label_from_at(a, b, constraint) -> Optional[tuple]:
    """Midpoint plus ``label_at``, in sketch millimetres."""
    at = getattr(constraint, 'label_at', None) if constraint is not None else None
    if at is None:
        return None
    try:
        dx = float(at[0].to('mm').magnitude)
        dy = float(at[1].to('mm').magnitude)
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(dx) or not math.isfinite(dy):
        return None
    return ((a[0] + b[0]) / 2.0 + dx, (a[1] + b[1]) / 2.0 + dy)


def _redundant_finding_origins(findings=None):
    """Origins K6 named as redundant extras. Empty when none were passed."""
    if not findings:
        return frozenset()
    return frozenset(
        getattr(item, 'origin', None)
        for item in findings
        if getattr(item, 'code', '') == 'redundant'
        and getattr(item, 'origin', None) is not None
    )


def dimension_boxes(sketch, findings=None) -> list:
    """Every dimension on ``sketch``, in sketch millimetres.

    The same :class:`DimensionBox` the sheet half produces, so
    ``dimension_at`` and ``resized_to`` are shared rather than written
    twice. ``drawn_mm`` equals ``length_mm`` because these boxes are in
    the model's own space — a sketch has no paper scale to undo, and the
    preview's zoom is applied when it paints, not here.

    ``index`` is the constraint's position in ``sketch.constraints``,
    which is what makes a box identifiable across a re-render.
    ``warning`` is true only when the caller passed the finding whose
    origin names that constraint. No findings means no warnings — this
    does not diagnose.
    """
    named = _redundant_finding_origins(findings)
    boxes = []
    for index, constraint in enumerate(
            getattr(sketch, 'constraints', ()) or ()):
        kind = getattr(constraint, 'kind', '')
        if kind not in _BOXED_KINDS:
            continue
        value = getattr(constraint, 'value', None)
        if getattr(constraint, 'is_reference', False):
            measured = getattr(constraint, 'reported_value', None)
            if measured is not None:
                value = measured
        if kind == 'angle':
            length_mm = _value_deg(value)
        else:
            length_mm = _value_mm(value)
        if length_mm is None or length_mm <= 0.0:
            # An undimensioned constraint, or one carrying a bare number.
            # Neither is something a drag can add millimetres to. A
            # zero angle is the parallel case and is not drawn as an arc.
            continue
        placed = _endpoints_mm(constraint)
        if placed is None:
            continue
        a, b, label, drawn_kind, centre = placed
        span = math.hypot(b[0] - a[0], b[1] - a[1])
        if span < 1e-6:
            continue                       # nothing drawn; nothing to grab
        origin = getattr(constraint, 'origin', None)
        sweep_deg = None
        if drawn_kind == _ARC_LENGTH_KIND:
            sweep_deg = _arc_sweep_deg(getattr(constraint, 'lhs', None))
        boxes.append(DimensionBox(
            index=index,
            label=label,
            a=a, b=b,
            text_pos=_label_position(a, b, len(boxes), constraint),
            length_mm=length_mm,
            drawn_mm=span,
            kind=drawn_kind,
            arc_centre=centre,
            reference=bool(getattr(constraint, 'is_reference', False)),
            warning=origin is not None and origin in named,
            sweep_deg=sweep_deg,
        ))
    return boxes


__all__ = [
    'ARROW_ASPECT', 'ARROW_LENGTH_PX', 'DIMENSIONED_KINDS',
    'DRIVING_RGBA', 'GEOMETRY_RGBA', 'HOVER_RGBA', 'INACTIVE_RGB',
    'LABEL_OFFSET_MM',
    'HALO_ALPHA',
    'LOCK_BADGE', 'MM_PER_METRE', 'OVERLAY0', 'REFERENCE_ALPHA',
    'REFERENCE_RGBA', 'SELECTED_RGBA',
    'SKETCH_DIMENSIONS_MENU_LABEL', 'SKETCH_DIMENSIONS_MENU_TOOLTIP',
    'SKETCH_DIMENSIONS_PALETTE_TITLE',
    'SKETCH_DIMENSIONS_VISIBLE_KEY',
    'SUBTEXT0', 'TEXT_CAP_PX', 'VIEWPORT_BG', 'WARNING_BADGE',
    'committed_ink_rgba', 'dimension_boxes', 'dimension_caption',
    'dimension_halo_hex', 'dimension_halo_rgba',
    'dimension_has_handles', 'draggable_dimension_boxes',
    'drawn_dimension', 'drawn_preview', 'ink_contrast_on_viewport',
    'preview_ink_rgba', 'preview_text_px', 'sitting_plate_hex',
    'viewport_contrast_background',
]
