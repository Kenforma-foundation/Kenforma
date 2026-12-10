"""Target and local-pixel anchor for the keyboard viewport context menu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence


ANCHOR_SELECTION = 'selection'
ANCHOR_CURSOR = 'cursor'
ANCHOR_CENTRE = 'view_centre'


@dataclass(frozen=True)
class KeyboardMenuPlan:
    """What the keyboard path feeds ``_menu_target``.

    ``local_x`` / ``local_y`` are view-local pixels, already clamped.
    """

    overlay: object = None
    pick: object = None
    uv: Optional[tuple] = None
    hit_kind: str = ''
    dimension: object = None
    local_x: float = 0.0
    local_y: float = 0.0
    anchor: str = ANCHOR_CENTRE


@dataclass(frozen=True)
class MenuPick:
    """A ``classify``-shaped pick the keyboard path can store."""

    instance_name: Optional[str] = None
    face: Optional[str] = None
    instance_index: int = -1
    identifier: Optional[str] = None
    edge: Optional[str] = None
    point: Optional[tuple] = None


def clamp_inside_view(x, y, width, height) -> tuple[float, float]:
    """Clamp a local-pixel point to the viewport. Degenerate → origin."""
    try:
        px, py, w, h = float(x), float(y), float(width), float(height)
    except (TypeError, ValueError):
        return (0.0, 0.0)
    if w <= 0.0 or h <= 0.0:
        return (0.0, 0.0)
    return (min(max(px, 0.0), w - 1.0), min(max(py, 0.0), h - 1.0))


def view_centre(width, height) -> tuple[float, float]:
    """Viewport centre, clamped (a 1×1 view is ``(0, 0)``)."""
    try:
        w, h = float(width), float(height)
    except (TypeError, ValueError):
        return (0.0, 0.0)
    return clamp_inside_view(w * 0.5, h * 0.5, w, h)


def cursor_inside_view(cursor, width, height) -> bool:
    """True when ``cursor`` is a ``(x, y)`` pair inside the view."""
    parsed = _xy(cursor)
    try:
        w, h = float(width), float(height)
    except (TypeError, ValueError):
        return False
    if parsed is None or w <= 0.0 or h <= 0.0:
        return False
    x, y = parsed
    return 0.0 <= x < w and 0.0 <= y < h


def overlay_anchor_uv(item) -> Optional[tuple]:
    """Sketch UV for the menu: midpoint, the point, or a curve centre."""
    if item is None:
        return None
    if _is_dimension(item):
        return _dimension_uv(item)
    start, end = _xy(getattr(item, 'start_uv', None)), _xy(getattr(item, 'end_uv', None))
    if start is not None and end is not None:
        return ((start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5)
    return _xy(getattr(item, 'uv', None)) or _xy(getattr(item, 'center_uv', None))


def overlay_hit_kind(item) -> str:
    """``line`` / ``point`` / ``arc`` / ``circle``, or ``''``."""
    if item is None or _is_dimension(item):
        return ''
    try:
        from kenforma.ui.sketch_entity_feedback import overlay_kind
        return overlay_kind(item)
    except (ImportError, TypeError, ValueError):
        return str(getattr(item, 'kind', '') or '')


def apply_keyboard_menu_plan(viewport, plan: KeyboardMenuPlan) -> None:
    """Write the same ``last_menu_*`` fields a right-click pick sets."""
    viewport._last_menu_pick = plan.pick
    viewport._last_menu_overlay = plan.overlay
    viewport._last_menu_uv = plan.uv
    viewport._last_menu_dimension = plan.dimension
    viewport._last_menu_hit_kind = plan.hit_kind


def resolve_keyboard_menu(
        *,
        sketch_active: bool,
        selected: Sequence = (),
        hovered=None,
        cursor=None,
        view_size=(0.0, 0.0),
        project_uv=None,
        selected_face: str = '',
        selected_instance: str = '',
        hover_pick=None,
        selected_pick=None,
        face_pick_point=None) -> KeyboardMenuPlan:
    """Selection first, else hover, else empty. Anchor is clamped."""
    width, height = _size(view_size)
    if sketch_active:
        return _resolve_sketch(
            selected=selected, hovered=hovered, cursor=cursor,
            width=width, height=height, project_uv=project_uv)
    return _resolve_part(
        selected_face=selected_face, selected_instance=selected_instance,
        hover_pick=hover_pick, selected_pick=selected_pick,
        face_pick_point=face_pick_point, cursor=cursor,
        width=width, height=height)


def project_overlay_uv(viewport, uv) -> Optional[tuple]:
    """Sketch UV metres → view-local pixels. None if the camera is missing."""
    parsed = _xy(uv)
    if parsed is None or viewport is None:
        return None
    overlay = getattr(viewport, '_sketch_overlay', None)
    try:
        overlay = overlay() if callable(overlay) else overlay
    except (AttributeError, RuntimeError, TypeError):
        overlay = None
    frame = None
    if overlay is not None:
        frame = getattr(overlay, 'sketch_frame', None)
        if callable(frame):
            try:
                frame = frame()
            except (AttributeError, RuntimeError, TypeError):
                frame = None
        if frame is None:
            frame = getattr(overlay, '_active_frame', None)
    if frame is None:
        frame = getattr(getattr(viewport, 'sketch_plane', None), 'frame', None)
    gl = getattr(viewport, '_gl_widget', None)
    camera = getattr(gl, '_camera', None) if gl is not None else None
    if frame is None or camera is None or gl is None:
        return None
    try:
        width, height = int(gl.width()), int(gl.height())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    try:
        import numpy as np
        from kenforma.ui.sketch_draw import world_from_uv
        from kenforma.ui.sketch_overlay import _build_projection, _project

        world = world_from_uv(frame, parsed[0], parsed[1])
        return _project(np.array(world), _build_projection(camera, width, height),
                        width, height)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None


def widget_size(widget) -> tuple[float, float]:
    """``(width, height)`` of a Qt widget, or ``(0, 0)``."""
    if widget is None:
        return (0.0, 0.0)
    try:
        return (float(widget.width()), float(widget.height()))
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return (0.0, 0.0)


def cursor_in_widget(widget):
    """Cursor in ``widget``-local pixels, or None."""
    if widget is None:
        return None
    try:
        from PyQt6.QtGui import QCursor
        local = widget.mapFromGlobal(QCursor.pos())
        return (float(local.x()), float(local.y()))
    except (AttributeError, ImportError, RuntimeError, TypeError, ValueError):
        return None


def global_from_local(widget, x: float, y: float):
    """Map a local-pixel pair to a global ``QPoint``."""
    from PyQt6.QtCore import QPoint

    point = QPoint(int(round(x)), int(round(y)))
    if widget is None:
        return point
    try:
        return widget.mapToGlobal(point)
    except (AttributeError, RuntimeError, TypeError):
        return point


def selected_menu_pick(window):
    """A classify-shaped pick for the window's current face / instance."""
    face = str(getattr(window, '_selected_face_identifier', '') or '').strip()
    instance = str(getattr(window, '_selected_instance_name', '') or '').strip()
    if not face and not instance:
        return None
    viewport = getattr(window, '_viewport', None)
    existing = getattr(viewport, 'last_menu_pick', None) if viewport else None
    if existing is not None:
        existing_face = (
            getattr(existing, 'face', None)
            or getattr(existing, 'identifier', None))
        existing_name = getattr(existing, 'instance_name', None)
        if (not face or str(existing_face or '') == face) and (
                not instance or str(existing_name or '') == instance):
            return existing
    return MenuPick(
        instance_name=instance or None,
        face=face or None,
        identifier=face or None,
        instance_index=0 if (face or instance) else -1,
    )


def face_pick_local(viewport, cursor=None):
    """Screen point of the last face pick, if we still have one."""
    pick = getattr(viewport, '_last_pick_result', None) if viewport else None
    if not _pick_hits(pick):
        return None
    for name in ('_last_gl_hover_pos', '_last_hover_pos'):
        parsed = _xy(getattr(viewport, name, None))
        if parsed is not None:
            return parsed
    return _xy(cursor)


def _resolve_sketch(*, selected, hovered, cursor, width, height,
                    project_uv) -> KeyboardMenuPlan:
    items = tuple(selected or ())
    if items:
        first = items[0]
        uv = overlay_anchor_uv(first)
        x, y, source = _selection_anchor(uv, cursor, width, height, project_uv)
        if _is_dimension(first):
            return KeyboardMenuPlan(
                dimension=first, uv=uv, local_x=x, local_y=y, anchor=source)
        return KeyboardMenuPlan(
            overlay=first, uv=uv, hit_kind=overlay_hit_kind(first),
            local_x=x, local_y=y, anchor=source)
    entity, kind = _hover_entity(hovered)
    if entity is not None:
        x, y, source = _cursor_or_centre(cursor, width, height)
        return KeyboardMenuPlan(
            overlay=entity, uv=overlay_anchor_uv(entity),
            hit_kind=kind or overlay_hit_kind(entity),
            local_x=x, local_y=y, anchor=source)
    x, y, source = _cursor_or_centre(cursor, width, height)
    return KeyboardMenuPlan(local_x=x, local_y=y, anchor=source)


def _resolve_part(*, selected_face, selected_instance, hover_pick,
                  selected_pick, face_pick_point, cursor, width,
                  height) -> KeyboardMenuPlan:
    face = str(selected_face or '').strip()
    instance = str(selected_instance or '').strip()
    if face or instance:
        pick = selected_pick
        if pick is None:
            pick = MenuPick(
                instance_name=instance or None,
                face=face or None,
                identifier=face or None,
                instance_index=0 if (face or instance) else -1,
            )
        x, y, source = _face_anchor(face_pick_point, cursor, width, height)
        return KeyboardMenuPlan(pick=pick, local_x=x, local_y=y, anchor=source)
    if _pick_hits(hover_pick) and cursor_inside_view(cursor, width, height):
        x, y, source = _cursor_or_centre(cursor, width, height)
        return KeyboardMenuPlan(
            pick=hover_pick, local_x=x, local_y=y, anchor=source)
    x, y, source = _cursor_or_centre(cursor, width, height)
    return KeyboardMenuPlan(local_x=x, local_y=y, anchor=source)


def _selection_anchor(uv, cursor, width, height, project_uv):
    projected = None
    if uv is not None and callable(project_uv):
        try:
            projected = project_uv(uv)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            projected = None
    pixel = _xy(projected)
    if pixel is not None:
        x, y = clamp_inside_view(pixel[0], pixel[1], width, height)
        return x, y, ANCHOR_SELECTION
    return _cursor_or_centre(cursor, width, height)


def _face_anchor(face_pick_point, cursor, width, height):
    pixel = _xy(face_pick_point)
    if pixel is not None:
        x, y = clamp_inside_view(pixel[0], pixel[1], width, height)
        return x, y, ANCHOR_SELECTION
    return _cursor_or_centre(cursor, width, height)


def _cursor_or_centre(cursor, width, height):
    if cursor_inside_view(cursor, width, height):
        x, y = _xy(cursor)
        return x, y, ANCHOR_CURSOR
    cx, cy = view_centre(width, height)
    return cx, cy, ANCHOR_CENTRE


def _hover_entity(hovered):
    if hovered is None:
        return None, ''
    entity = getattr(hovered, 'entity', None)
    if entity is not None:
        return entity, str(getattr(hovered, 'kind', '') or '')
    if _is_overlay(hovered) or _is_dimension(hovered):
        return hovered, overlay_hit_kind(hovered)
    return None, ''


def _pick_hits(pick) -> bool:
    if pick is None:
        return False
    if getattr(pick, 'face', None) or getattr(pick, 'identifier', None):
        return True
    if getattr(pick, 'edge', None):
        return True
    name = getattr(pick, 'instance_name', None)
    index = getattr(pick, 'instance_index', None)
    return name is not None or (isinstance(index, int) and index >= 0)


def _is_dimension(item) -> bool:
    try:
        from kenforma.ui.sketch_click import OverlayDimension
    except ImportError:
        OverlayDimension = ()
    if OverlayDimension and isinstance(item, OverlayDimension):
        return True
    return type(item).__name__ == 'OverlayDimension'


def _is_overlay(item) -> bool:
    try:
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint,
        )
    except ImportError:
        return False
    return isinstance(item, (OverlayCircle, OverlayLine, OverlayPoint))


def _dimension_uv(item) -> Optional[tuple]:
    point = _xy(getattr(item, 'uv', None))
    if point is not None:
        return point
    text = _xy(getattr(item, 'text_pos', None))
    if text is None:
        return None
    return (text[0] / 1000.0, text[1] / 1000.0)


def _xy(value) -> Optional[tuple]:
    if value is None:
        return None
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        try:
            x, y = float(value.x()), float(value.y())
        except (AttributeError, TypeError, ValueError):
            try:
                x, y = float(value.x), float(value.y)
            except (AttributeError, TypeError, ValueError):
                return None
    if x != x or y != y:
        return None
    return (x, y)


def _size(view_size) -> tuple[float, float]:
    return _xy(view_size) or (0.0, 0.0)
