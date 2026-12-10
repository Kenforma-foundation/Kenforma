"""
kenforma.ui.sketch_relations
============================
Sketch relation glyphs for the sitting sketch.

No Qt. The overlay paints chips this module places; the viewport
hit-tests those chips. Over-define styling reuses K6 / 9d findings
(``redundant`` extras get a warning marker; a contradiction does
not paint red on any one relation — that is K6b). Delete of a
selected chip lives in ``sketch_relation_delete``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

from kenforma.ui.icon_ink import SUBTEXT0, SURFACE
from kenforma.ui.sketch_dimension import WARNING_BADGE
from kenforma.ui.sketch_status import is_dimension_finding


#: View menu caption. Ampersand is the mnemonic.
SKETCH_RELATIONS_MENU_LABEL = 'Sketch &Relations'

#: Ctrl+K row. Distinct from the menu caption on purpose.
SKETCH_RELATIONS_PALETTE_TITLE = 'Show sketch relations'

#: QSettings key. Camel-case, like ``axisTriadVisible``. Default ON.
SKETCH_RELATIONS_VISIBLE_KEY = 'sketchRelationsVisible'

GLYPH_SIZE_PX = 15
GLYPH_GAP_PX = 2
GLYPH_STACK_MAX = 8

#: Spec relation kinds that get a chip. Non-spec kinds draw nothing.
_KIND_ALIASES = {
    'horizontally_symmetric': 'symmetric',
    'vertically_symmetric': 'symmetric',
    'equal_angle': 'equal',
    'fix': 'fixed_point',
}

#: Display names. Letters are the icon fallback.
RELATION_TITLES: dict[str, str] = {
    'horizontal': 'Horizontal',
    'vertical': 'Vertical',
    'coincident': 'Coincident',
    'parallel': 'Parallel',
    'perpendicular': 'Perpendicular',
    'equal': 'Equal',
    'tangent': 'Tangent',
    'fixed_point': 'Fixed',
    'symmetric': 'Symmetric',
    'on_curve': 'On curve',
    'midpoint': 'Midpoint',
    'concentric': 'Concentric',
    'collinear': 'Collinear',
    'merge': 'Merge',
    'equal_curve_length': 'Equal curve length',
    'curvature': 'Curvature',
}

RELATION_LETTERS: dict[str, str] = {
    'horizontal': 'H',
    'vertical': 'V',
    'coincident': 'C',
    'parallel': '∥',
    'perpendicular': '⊥',
    'equal': '=',
    'tangent': 'T',
    'fixed_point': 'F',
    'symmetric': 'S',
    'on_curve': 'P',
    'midpoint': 'M',
    'concentric': '⊙',
    'collinear': 'L',
    'merge': '⋈',
    'equal_curve_length': 'ℓ',
    'curvature': 'κ',
}

#: Stroke recipes the overlay can draw. Missing keys use a neutral box.
RELATION_ICONS: dict[str, str] = {
    'horizontal': 'h',
    'vertical': 'v',
    'parallel': 'parallel',
    'perpendicular': 'perp',
    'coincident': 'dot',
    'equal': 'equal',
    'tangent': 'tangent',
    'fixed_point': 'lock',
    'symmetric': 'symmetric',
    'on_curve': 'on_curve',
    'midpoint': 'midpoint',
    'concentric': 'concentric',
    'collinear': 'collinear',
    'merge': 'merge',
    'equal_curve_length': 'equal_curve_length',
    'curvature': 'curvature',
}

SPEC_RELATION_KINDS = frozenset(RELATION_TITLES)

#: Context-menu row on a selected chip.
KEY_DELETE_RELATION = 'sketch_delete_relation'
DELETE_RELATION_LABEL = 'Delete relation'

#: Display/Delete Relations panel. Delete all / skip-and-count / Delete key
#: are chunk 4. Canvas chip delete keeps ``Deleted Horizontal (L1)``.
PANEL_TITLE = 'Relations'
DISPLAY_DELETE_RELATIONS_LABEL = 'Display/Delete Relations'
SHOW_IN_RELATIONS_LABEL = 'Show in Relations panel'
KEY_SHOW_IN_RELATIONS = 'sketch_show_in_relations'

#: Sketch ▸ Add Relations Automatically. Private engine, public factories.
ADD_RELATIONS_AUTOMATICALLY_LABEL = 'Add Relations Automatically'
ADD_RELATIONS_AUTOMATICALLY_PALETTE_TITLE = 'Add Relations Automatically'
KEY_ADD_RELATIONS_AUTOMATICALLY = 'add_relations_automatically'
TIP_ADD_RELATIONS_AUTOMATICALLY = (
    'Infer relations on the open sketch, then apply the ones you keep.')
TIP_ADD_RELATIONS_NEED_SKETCH = (
    'Sit a sketch on a plane, then add relations automatically.')
EMPTY_AUTO_RELATIONS = 'No relations to add.'
AUTO_RELATIONS_PREVIEW_HINT = (
    'Untick a relation to leave it out. Apply writes one undoable edit. '
    'Endpoints farther than 1 µm (or 1e-6 of the sketch size) stay free.')
AUTO_RELATIONS_HINT_TOOLTIP = (
    'Relates geometry that already matches: points within the larger of '
    '1 µm or 1e-6 × the sketch diagonal, and lines within 1° of '
    'horizontal, vertical or parallel. It does not close gaps.')
SELECT_ALL_AUTO_RELATIONS_LABEL = 'Select all'
SELECT_NONE_AUTO_RELATIONS_LABEL = 'Select none'
APPLY_AUTO_RELATIONS_LABEL = 'Apply'
CANCEL_AUTO_RELATIONS_LABEL = 'Cancel'
MSG_AUTO_ADDED_ONE = 'Added 1 relation. Ctrl+Z to undo.'
MSG_AUTO_ADDED_MANY = 'Added {n} relations. Ctrl+Z to undo.'
MSG_AUTO_NONE_TICKED = 'No relations selected; nothing was changed.'
MSG_AUTO_NO_SKETCH = 'This plane has no sketch to add relations to.'
MSG_AUTO_NO_SKETCH_FIX = 'Draw on the overlay first.'
#: Diagnose failed — not the same as "not over-defined".
MSG_AUTO_DIAGNOSIS_UNKNOWN = (
    '⚠ Over-defining status could not be checked.')
MSG_AUTO_STALE_RUN = (
    'The file changed since the last run. Run (F5), then add relations again.')
MSG_AUTO_SKIPPED_UNNAMED = (
    'Skipped {m} relation(s): the geometry has no name. '
    'Name it in the file (L1 = sk.line(...)) and try again.')
MSG_AUTO_SKIPPED_EDIT = 'Skipped {m}: could not edit the file there.'
SKIP_UNNAMED = 'unnamed'
SKIP_EDIT = 'edit'
#: Shared with ``sitting_sketch_function`` — match this, not a substring.
ERROR_NO_SKETCH = 'no_sketch'
AUTO_RELATION_KIND_ORDER = (
    'coincident', 'horizontal', 'vertical', 'tangent', 'concentric',
    'parallel', 'perpendicular', 'equal',
)
SCOPE_SELECTED = 'Selected'
SCOPE_ALL = 'All'
TYPE_ALL = 'All types'
TYPE_OVER_DEFINING = 'Over-defining'
#: Sentinel for the type dropdown. Not a ``SPEC_RELATION_KINDS`` entry.
KIND_OVER_DEFINING = 'over_defining'
STATUS_ALL = 'All statuses'
STATUS_SATISFIED = 'Satisfied'
STATUS_OVER_DEFINING = TYPE_OVER_DEFINING
STATUS_DANGLING = 'Dangling'
STATUS_SUPPRESSED = 'Suppressed'
#: Sentinel for the Status dropdown. Not a ``SPEC_RELATION_KINDS`` entry.
KIND_DANGLING = 'dangling'
KIND_SUPPRESSED = 'suppressed'
DELETE_LABEL = 'Delete'
DELETE_ALL_LABEL = 'Delete all'
SUPPRESS_LABEL = 'Suppress'
RESTORE_LABEL = 'Restore'
REPLACE_LABEL = 'Replace'
TIP_DELETE = 'Delete the selected relations (Del)'
TIP_DELETE_ALL = 'Delete all relations in this list'
TIP_SUPPRESS = 'Suppress or restore the selected relations'
TIP_RESTORE = 'Restore the selected suppressed relations'
TIP_REPLACE = 'Replace one operand of the selected relation'
TIP_REPLACE_NEED_PICK = (
    'Pick a sketch entity that is not already on this row, then Replace.')
EMPTY_ALL = 'No relations in this sketch.'
EMPTY_SELECTED = 'No relations on the selection.'
EMPTY_OVER_DEFINING = 'No over-defining relations.'
EMPTY_DANGLING = 'No dangling relations.'
EMPTY_SUPPRESSED = 'No suppressed relations.'
EMPTY_STALE = 'Over-defining status out of date: press F5'
MSG_PANEL_DELETED_ONE = 'Deleted 1 relation. Ctrl+Z to undo.'
MSG_PANEL_DELETED_MANY = 'Deleted {n} relations. Ctrl+Z to undo.'
MSG_PANEL_SUPPRESSED_ONE = 'Suppressed 1 relation. Ctrl+Z to undo.'
MSG_PANEL_SUPPRESSED_MANY = 'Suppressed {n} relations. Ctrl+Z to undo.'
MSG_PANEL_RESTORED_ONE = 'Restored 1 relation. Ctrl+Z to undo.'
MSG_PANEL_RESTORED_MANY = 'Restored {n} relations. Ctrl+Z to undo.'
MSG_PANEL_UPDATED_ONE = 'Updated 1 relation. Ctrl+Z to undo.'
MSG_PANEL_UPDATED_MANY = 'Updated {n} relations. Ctrl+Z to undo.'
MSG_PANEL_REPLACED = 'Replaced {old} with {new}. Ctrl+Z to undo.'
MSG_PANEL_SUPPRESS_MIXED = 'Suppressed {n}, restored {m}. Ctrl+Z to undo.'
MSG_PANEL_SUPPRESS_REFUSED_ONE = (
    '1 selected relation could not be suppressed; nothing was changed.')
MSG_PANEL_SUPPRESS_REFUSED_MANY = (
    '{m} selected relations could not be suppressed; nothing was changed.')
#: How long a panel-delete sentence owns the status bar over the DOF line.
PANEL_DELETED_HOLD_S = 3.0
MSG_PANEL_PARTIAL_ONE = 'Deleted 1 relation. {m} could not be removed.'
MSG_PANEL_PARTIAL_MANY = 'Deleted {n} relations. {m} could not be removed.'
CONFIRM_DELETE_ALL_TITLE = 'Delete all'
CONFIRM_DELETE_ALL = 'Delete {n} relations in this filtered list?'

PANEL_TOKEN = SURFACE
INK_TOKEN = SUBTEXT0
HOVER_TOKEN = 'hover'
SELECTED_TOKEN = 'selected'


def coerce_visible(value, default: bool = True) -> bool:
    """QSettings may hand back a bool, 0/1, or the ini strings."""
    if value is None:
        return bool(default)
    if isinstance(value, str):
        return value.strip().lower() not in ('false', '0', '')
    return bool(value)


@dataclass(frozen=True)
class RelationGlyph:
    """One chip, on one entity, for one constraint."""

    relation_id: int
    kind: str
    entity_name: str
    entity_names: tuple[str, ...]
    lineno: int
    warning: bool
    letter: str
    title: str
    anchor_uv: tuple
    role: str
    stack_uv: tuple
    offset_uv: tuple
    arg_index: int = 0
    column: int = -1
    call_index: int = -1
    dangling: bool = False
    entities: tuple = ()
    suppressed: bool = False


@dataclass(frozen=True)
class PlacedGlyph:
    """A chip after screen-space placement."""

    glyph: RelationGlyph
    x: float
    y: float
    size: float
    collapsed: int = 0
    expanded: bool = False

    @property
    def relation_id(self) -> int:
        return self.glyph.relation_id

    @property
    def entity_names(self) -> tuple[str, ...]:
        return self.glyph.entity_names

    @property
    def lineno(self) -> int:
        return self.glyph.lineno

    @property
    def warning(self) -> bool:
        return self.glyph.warning

    @property
    def letter(self) -> str:
        return self.glyph.letter

    @property
    def title(self) -> str:
        return self.glyph.title

    @property
    def kind(self) -> str:
        return self.glyph.kind

    @property
    def extra(self) -> int:
        return int(self.collapsed)

    @property
    def arg_index(self) -> int:
        return int(getattr(self.glyph, 'arg_index', 0) or 0)

    @property
    def column(self) -> int:
        raw = getattr(self.glyph, 'column', -1)
        try:
            return int(raw)
        except (TypeError, ValueError):
            return -1

    @property
    def call_index(self) -> int:
        raw = getattr(self.glyph, 'call_index', -1)
        try:
            return int(raw)
        except (TypeError, ValueError):
            return -1

    @property
    def dangling(self) -> bool:
        return bool(getattr(self.glyph, 'dangling', False))

    @property
    def suppressed(self) -> bool:
        return bool(getattr(self.glyph, 'suppressed', False))

    @property
    def entities(self) -> tuple:
        return tuple(getattr(self.glyph, 'entities', ()) or ())

    def contains(self, x: float, y: float) -> bool:
        half = self.size * 0.5
        return (
            abs(float(x) - self.x) <= half
            and abs(float(y) - self.y) <= half
        )

    def rect(self) -> tuple:
        half = self.size * 0.5
        return (self.x - half, self.y - half, self.size, self.size)


def spec_relation_kind(kind: str) -> str:
    """Canonical spec kind, or ``''`` when this constraint gets no chip."""
    mapped = _KIND_ALIASES.get(kind, kind)
    return mapped if mapped in SPEC_RELATION_KINDS else ''


def relation_title(kind: str) -> str:
    return RELATION_TITLES.get(kind, (kind or 'Relation').replace('_', ' ').title())


def relation_letter(kind: str) -> str:
    return RELATION_LETTERS.get(kind, (kind[:1] or '?').upper())


def relation_icon_key(kind: str) -> str:
    """Stroke recipe name from ``RELATION_ICONS``, or ``''`` (neutral fallback)."""
    return RELATION_ICONS.get(kind, '')


def is_relation_kind(kind: str) -> bool:
    return bool(spec_relation_kind(kind))


def draw_relation_icon(painter, rect, icon: str, ink, letter: str = '') -> None:
    """Chip stroke icon inside ``rect``. Unknown keys use a neutral box.

    Shared by the canvas chip and the Relations panel row. Qt is
    imported here so this module stays importable without PyQt6.
    An unknown recipe always paints the box: a caller-supplied
    letter is ignored, ``?`` stays the dangling corner badge, and
    the first letter of the key is never used (an ``f…`` key must
    not impersonate Fixed). ``letter`` is accepted for callers and
    unused on a known recipe.
    """
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QBrush, QPen

    painter.setPen(QPen(ink, 1.4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    pad = 3.0
    left, right = x + pad, x + w - pad
    top, bottom = y + pad, y + h - pad
    mid_x, mid_y = x + w * 0.5, y + h * 0.5
    if icon == 'h':
        painter.drawLine(QPointF(left, mid_y), QPointF(right, mid_y))
    elif icon == 'v':
        painter.drawLine(QPointF(mid_x, top), QPointF(mid_x, bottom))
    elif icon == 'parallel':
        painter.drawLine(
            QPointF(left + 1, bottom - 1), QPointF(right - 3, top + 1))
        painter.drawLine(
            QPointF(left + 3, bottom - 1), QPointF(right - 1, top + 1))
    elif icon == 'perp':
        painter.drawLine(QPointF(left, bottom - 2), QPointF(right, bottom - 2))
        painter.drawLine(QPointF(mid_x, top), QPointF(mid_x, bottom - 2))
    elif icon == 'dot':
        painter.setBrush(QBrush(ink))
        painter.drawEllipse(QPointF(mid_x, mid_y), 2.2, 2.2)
    elif icon == 'equal':
        painter.drawLine(QPointF(left, mid_y - 2), QPointF(right, mid_y - 2))
        painter.drawLine(QPointF(left, mid_y + 2), QPointF(right, mid_y + 2))
    elif icon == 'tangent':
        painter.drawEllipse(QPointF(mid_x - 1, mid_y), 3.0, 3.0)
        painter.drawLine(QPointF(left, bottom - 1), QPointF(right, bottom - 1))
    elif icon == 'lock':
        painter.drawRect(QRectF(left + 1, mid_y - 1, w - 8, 4))
        painter.drawArc(QRectF(left + 2, top + 1, w - 10, 6), 0, 180 * 16)
    elif icon == 'symmetric':
        painter.drawLine(QPointF(mid_x, top), QPointF(mid_x, bottom))
        painter.drawArc(
            QRectF(left, top + 1, 4.2, h - 6), -90 * 16, 180 * 16)
        painter.drawArc(
            QRectF(right - 4.2, top + 1, 4.2, h - 6), 90 * 16, 180 * 16)
    elif icon == 'on_curve':
        painter.drawArc(
            QRectF(left, top + 1.5, w - 6, h - 3), 15 * 16, 150 * 16)
        painter.setBrush(QBrush(ink))
        painter.drawEllipse(QPointF(right - 1.0, mid_y + 1.2), 1.8, 1.8)
    elif icon == 'midpoint':
        painter.drawLine(QPointF(left, mid_y), QPointF(right, mid_y))
        painter.setBrush(QBrush(ink))
        painter.drawEllipse(QPointF(mid_x, mid_y), 1.7, 1.7)
    elif icon == 'concentric':
        painter.drawEllipse(QPointF(mid_x, mid_y), 4.4, 4.4)
        painter.drawEllipse(QPointF(mid_x, mid_y), 2.0, 2.0)
    elif icon == 'collinear':
        painter.drawLine(
            QPointF(left, bottom - 0.5), QPointF(mid_x - 1.6, mid_y + 0.4))
        painter.drawLine(
            QPointF(mid_x + 1.6, mid_y - 0.4), QPointF(right, top + 0.5))
    elif icon == 'merge':
        painter.setBrush(QBrush(ink))
        painter.drawEllipse(QPointF(mid_x - 1.8, mid_y), 2.1, 2.1)
        painter.drawEllipse(QPointF(mid_x + 1.8, mid_y), 2.1, 2.1)
    elif icon == 'equal_curve_length':
        painter.drawArc(
            QRectF(left, mid_y - 5.0, w - 6, 5.5), 25 * 16, 130 * 16)
        painter.drawArc(
            QRectF(left, mid_y + 0.2, w - 6, 5.5), 25 * 16, 130 * 16)
    elif icon == 'curvature':
        painter.drawArc(
            QRectF(left, top + 1.2, w - 6.5, h - 2.4), -40 * 16, 260 * 16)
        painter.drawArc(
            QRectF(mid_x + 0.2, mid_y - 2.4, 4.6, 4.6), 40 * 16, 200 * 16)
    else:
        box_w = 6.0
        painter.drawRect(QRectF(
            mid_x - box_w * 0.5, mid_y - box_w * 0.5, box_w, box_w))


def paint_relation_warning_badge(painter, rect) -> None:
    """Filled triangle in the top-right corner. Shape, not hue (issue 3417)."""
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QBrush, QColor, QPen, QPolygonF

    right, top = rect.right(), rect.top()
    triangle = QPolygonF((
        QPointF(right - 4.0, top + 0.5),
        QPointF(right - 0.5, top + 0.5),
        QPointF(right - 0.5, top + 4.0),
    ))
    painter.setPen(QPen(QColor(INK_TOKEN), 1))
    painter.setBrush(QBrush(QColor(INK_TOKEN)))
    painter.drawPolygon(triangle)


def paint_relation_dangling_marker(painter, rect, fill=None) -> None:
    """Question-mark corner badge. Backed so it stays off the strokes."""
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QBrush, QColor, QFont, QPen

    fill = QColor(fill if fill is not None else PANEL_TOKEN)
    ink = QColor(INK_TOKEN)
    box = QRectF(rect.right() - 8.0, rect.top(), 8.0, 8.0)
    painter.save()
    painter.setPen(QPen(ink, 1))
    painter.setBrush(QBrush(fill))
    painter.drawRoundedRect(box, 1.2, 1.2)
    font = QFont(painter.font())
    font.setPixelSize(8)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QPen(ink))
    painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), '?')
    painter.restore()


def paint_relation_chip(
    painter, rect, *, kind, letter='', warning=False, dangling=False,
    collapsed=0, fill=None, ink=None, suppressed=False,
) -> None:
    """One chip: stroke icon (or the neutral box), then a corner status marker.

    An Over-defining chip keeps its icon and adds the warning
    triangle. A Dangling chip uses a ``?`` so the two differ by
    shape, not only hue (issue 3417). Dangling ranks first, the
    same as ``RelationRow.status``: a chip that is both warning
    and dangling shows only the ``?``.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QBrush, QColor, QPen

    ink = QColor(ink if ink is not None else INK_TOKEN)
    fill = QColor(fill if fill is not None else PANEL_TOKEN)
    if suppressed:
        ink.setAlpha(120)
        fill.setAlpha(max(40, fill.alpha() // 2))
    painter.setPen(QPen(ink, 1, Qt.PenStyle.DashLine if suppressed else Qt.PenStyle.SolidLine))
    painter.setBrush(QBrush(fill))
    painter.drawRoundedRect(rect, 3, 3)
    icon = relation_icon_key(kind)
    draw_relation_icon(painter, rect, icon, ink, letter=letter)
    extra = int(collapsed or 0)
    if extra:
        painter.setPen(QPen(ink))
        painter.drawText(
            rect, int(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight),
            f'+{extra}')
    if dangling:
        paint_relation_dangling_marker(painter, rect, fill=fill)
    elif warning:
        paint_relation_warning_badge(painter, rect)


def glyph_caption(placed) -> str:
    """Letter, optional ⚠ for a K6 extra, optional ``+n`` collapse.

    Dangling ranks first (same as ``RelationRow.status``), so a
    redundant extra that is also dangling keeps the letter only.
    """
    letter = getattr(placed, 'letter', '') or '?'
    dangling = bool(getattr(placed, 'dangling', False))
    if getattr(placed, 'warning', False) and not dangling:
        letter = f'{letter}{WARNING_BADGE}'
    extra = int(getattr(placed, 'collapsed', 0) or getattr(placed, 'extra', 0) or 0)
    if extra:
        letter = f'{letter}+{extra}'
    return letter


def tooltip_text(glyph) -> str:
    """``Parallel: L1, L3``. Extra collapsed chips stay on the same relation."""
    title = getattr(glyph, 'title', '') or relation_title(
        getattr(glyph, 'kind', ''))
    names = tuple(getattr(glyph, 'entity_names', ()) or ())
    if not names:
        return title
    return f'{title}: {", ".join(names)}'


def _named(obj) -> str:
    name = getattr(obj, 'name', None)
    return name if isinstance(name, str) and name else ''


def _is_sketch_entity(obj) -> bool:
    from kenforma.sketch import SketchEntity

    return isinstance(obj, SketchEntity)


def _unwrap_for_placement(entity):
    """Underlying geometry for UV only. The wrapper keeps the name."""
    from kenforma.sketch import SketchConstruction

    current = entity
    while isinstance(current, SketchConstruction):
        current = getattr(current, 'underlying', None)
        if current is None:
            return None
    return current


def relation_entities(expr) -> list:
    """Named entities a constraint binds, registration order.

    ``lhs`` / ``rhs`` first, then every ``SketchEntity`` in
    ``params`` (``about``, ``a2`` / ``b2``, ``point_b`` / ``line_b``).
    """
    seen: set[str] = set()
    items: list = []
    params = getattr(expr, 'params', None) or {}
    candidates = [getattr(expr, 'lhs', None), getattr(expr, 'rhs', None)]
    candidates.extend(params.values())
    for obj in candidates:
        if not _is_sketch_entity(obj):
            continue
        name = _named(obj)
        if not name or name in seen:
            continue
        seen.add(name)
        items.append(obj)
    return items


def _operand_registered(sketch, entity) -> bool:
    """True when ``entity`` is still registered on ``sketch``.

    The origin is identity, not a name. ``get_entity('origin')``
    raises after the origin-pick change, so ``is_origin`` is
    checked first.
    """
    if sketch is not None:
        checker = getattr(sketch, 'is_origin', None)
        if callable(checker) and checker(entity):
            return True
    name = _named(entity)
    if not name or sketch is None:
        return False
    getter = getattr(sketch, 'get_entity', None)
    if not callable(getter):
        return False
    return getter(name) is entity


def _center_of(entity):
    """Arc / circle centre. Checked before start/end — those exist on arcs too."""
    return getattr(entity, 'center', None) or getattr(entity, 'centre', None)


def _entity_role(entity) -> str:
    """``line`` / ``point`` / ``arc`` / ``circle`` for the Entities list."""
    placed = _unwrap_for_placement(entity)
    if placed is None:
        placed = entity
    type_name = getattr(getattr(placed, 'entity_type', None), 'name', '') or ''
    mapped = {
        'CIRCLE': 'circle',
        'ARC': 'arc',
        'LINE': 'line',
        'POINT': 'point',
    }.get(type_name)
    if mapped:
        return mapped
    if _center_of(placed) is not None:
        if (getattr(placed, 'start', None) is not None
                and getattr(placed, 'end', None) is not None):
            return 'arc'
        return 'circle'
    if getattr(placed, 'start', None) is not None and getattr(
            placed, 'end', None) is not None:
        return 'line'
    return 'point'


def _uv_of(entity) -> Optional[tuple]:
    placed = _unwrap_for_placement(entity)
    if placed is None:
        return None
    x = getattr(placed, 'x', None)
    y = getattr(placed, 'y', None)
    if x is not None and y is not None:
        try:
            return (float(x), float(y))
        except (TypeError, ValueError):
            return None
    center = _center_of(placed)
    if center is not None:
        try:
            return (float(center.x), float(center.y))
        except (AttributeError, TypeError, ValueError):
            return None
    start = getattr(placed, 'start', None)
    end = getattr(placed, 'end', None)
    if start is not None and end is not None:
        try:
            return (
                (float(start.x) + float(end.x)) * 0.5,
                (float(start.y) + float(end.y)) * 0.5,
            )
        except (AttributeError, TypeError, ValueError):
            return None
    start_point = getattr(placed, 'start_point', None)
    if callable(start_point):
        try:
            point = start_point()
            return (float(point.x), float(point.y))
        except (AttributeError, TypeError, ValueError):
            return None
    return None


def _line_axes(entity) -> tuple:
    placed = _unwrap_for_placement(entity)
    if placed is None:
        placed = entity
    start = getattr(placed, 'start', None)
    end = getattr(placed, 'end', None)
    try:
        dx = float(end.x) - float(start.x)
        dy = float(end.y) - float(start.y)
    except (AttributeError, TypeError, ValueError):
        return (1.0, 0.0), (0.0, 1.0)
    span = (dx * dx + dy * dy) ** 0.5
    if span < 1e-12:
        return (1.0, 0.0), (0.0, 1.0)
    along = (dx / span, dy / span)
    # Dimension labels sit on the left of a→b; glyphs take the other side.
    offset = (along[1], -along[0])
    return along, offset


def _optional_int(obj, name: str):
    """``int`` field on ``obj``, or ``None`` when unset / unreadable."""
    if obj is None or not hasattr(obj, name):
        return None
    raw = getattr(obj, name, None)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _finding_expr(finding):
    """The constraint object a finding names, when K6 attached one."""
    for name in ('expr', 'constraint'):
        expr = getattr(finding, name, None)
        if expr is not None:
            return expr
    return None


def _finding_kind_and_names(finding) -> tuple[str, tuple[str, ...]] | None:
    """``(kind, entity names)`` from a K6 label, or ``None``.

    ``parallel(L1, L3)`` and ``parallel(L1,L3)`` both yield
    ``('parallel', ('L1', 'L3'))``. A kind-only label keeps empty
    names. An empty label cannot attribute below the call.
    """
    from kenforma.ui.sketch_dof import finding_entity_names

    label = getattr(finding, 'label', '') or ''
    kind, _sep, _rest = label.partition('(')
    kind = kind.strip()
    if not kind:
        return None
    return kind, tuple(finding_entity_names(finding))


def _kinds_match(finding_kind: str, expr_kind: str) -> bool:
    if finding_kind == expr_kind:
        return True
    mapped = spec_relation_kind(finding_kind)
    other = spec_relation_kind(expr_kind)
    return bool(mapped) and mapped == other


def _expr_matches_finding_identity(expr, identity) -> bool:
    """True when ``identity`` (kind, names) names this constraint."""
    kind, names = identity
    raw = getattr(expr, 'kind', '') or ''
    if not _kinds_match(kind, raw):
        return False
    if not names:
        return True
    expr_names = tuple(
        _named(item) for item in relation_entities(expr) if _named(item)
    )
    return expr_names == names


def _indices_sharing_origin(constraints, origin) -> list[int]:
    if origin is None:
        return []
    return [
        index
        for index, expr in enumerate(constraints)
        if getattr(expr, 'origin', None) == origin
    ]


def _matches_for_finding(finding, constraints) -> list[int]:
    """Constraint indices this K6 extra names, or ``[]`` if unattributed.

    Prefer the expr object, then ``(origin, arg_index)``. A finding
    that only carries the call origin matches the sole argument of
    that call. Several arguments sharing the origin need a kind /
    entity identity; if that is missing or not unique, flag nothing.
    """
    expr = _finding_expr(finding)
    if expr is not None:
        return [index for index, item in enumerate(constraints) if item is expr]

    origin = getattr(finding, 'origin', None)
    sharing = _indices_sharing_origin(constraints, origin)
    if not sharing:
        return []

    arg_index = _optional_int(finding, 'arg_index')
    if arg_index is not None:
        return [
            index for index in sharing
            if _arg_index_for(constraints, index) == arg_index
        ]

    if len(sharing) == 1:
        return sharing

    identity = _finding_kind_and_names(finding)
    if identity is None:
        return []
    matches = [
        index for index in sharing
        if _expr_matches_finding_identity(constraints[index], identity)
    ]
    if len(matches) == 1:
        return matches
    return []


def _redundant_extra_indices(constraints, findings) -> frozenset[int]:
    """Indices K6 named as a redundant extra, attributed per argument."""
    flagged: set[int] = set()
    for finding in findings or ():
        if getattr(finding, 'code', None) != 'redundant':
            continue
        if is_dimension_finding(finding):
            continue
        flagged.update(_matches_for_finding(finding, constraints))
    return frozenset(flagged)


def _is_redundant_extra(expr, findings, constraints=None) -> bool:
    """True when K6 named this extra. A contradiction is not a warning.

    Attribution is per argument of one ``sk.constrain(...)`` call
    (issue 3464 / 3449 B1). Matching the call origin alone would
    flag every argument. When ``constraints`` is omitted, the
    expression is treated as the only sibling.
    """
    siblings = list(constraints) if constraints is not None else [expr]
    extras = _redundant_extra_indices(siblings, findings)
    for index, item in enumerate(siblings):
        if item is expr:
            return index in extras
    return False


def live_findings(session, report, sketch):
    """Findings only when ``report`` is for this sitting sketch.

    A stale DOF report (``session.sketch is not sketch``) must not
    paint a warning marker. Same guard as ``_entity_color_key_from_report``.
    ``None`` means the Over-defining list is out of date (issue 3464
    S1) until a new request lands.
    """
    if session is None or report is None:
        return None
    if getattr(session, 'sketch', None) is not sketch:
        return None
    return getattr(report, 'findings', None)


def findings_are_stale(session, report, sketch) -> bool:
    """True when K6 extras cannot be attributed to this sitting sketch."""
    return live_findings(session, report, sketch) is None


def _origin_int(origin, name: str) -> int:
    """``origin.column`` / ``origin.call_index``, or ``-1`` when unset."""
    if origin is None:
        return -1
    raw = getattr(origin, name, None)
    if raw is None:
        return -1
    try:
        return int(raw)
    except (TypeError, ValueError):
        return -1


def _arg_index_for(constraints, index: int) -> int:
    """How many earlier constraints share this ``origin``.

    One ``sk.constrain(a, b)`` registers both with the same origin;
    the k-th is ``args[k]``. Unset origins stay at 0.
    """
    if index < 0 or index >= len(constraints):
        return 0
    origin = getattr(constraints[index], 'origin', None)
    if origin is None:
        return 0
    return sum(
        1 for earlier in constraints[:index]
        if getattr(earlier, 'origin', None) == origin
    )


@dataclass(frozen=True)
class RelationEntity:
    """One bound operand on a Relations-panel row."""

    name: str
    role: str
    missing: bool = False

    @property
    def caption(self) -> str:
        parts = [self.name, self.role]
        if self.missing:
            parts.append('Missing')
        return ' '.join(part for part in parts if part)


def _bound_entities(sketch, expr) -> tuple[RelationEntity, ...]:
    """Named operands, including ones no longer registered."""
    bound: list[RelationEntity] = []
    for item in relation_entities(expr):
        name = _named(item)
        if not name:
            continue
        bound.append(RelationEntity(
            name=name,
            role=_entity_role(item),
            missing=not _operand_registered(sketch, item),
        ))
    return tuple(bound)


def _constraint_fields(index, expr, constraints, extras, sketch):
    """Shared row / glyph fields for one constraint, or ``None``."""
    raw = getattr(expr, 'kind', '') or ''
    kind = spec_relation_kind(raw)
    if not kind:
        return None
    all_entities = relation_entities(expr)
    live = [
        item for item in all_entities if _operand_registered(sketch, item)
    ]
    bound = _bound_entities(sketch, expr)
    names = tuple(item.name for item in bound)
    dangling = any(item.missing for item in bound)
    origin = getattr(expr, 'origin', None)
    return {
        'relation_id': index,
        'kind': kind,
        'title': relation_title(kind),
        'letter': relation_letter(kind),
        'entity_names': names,
        'lineno': int(getattr(origin, 'line', 0) or 0),
        'column': _origin_int(origin, 'column'),
        'call_index': _origin_int(origin, 'call_index'),
        'arg_index': _arg_index_for(constraints, index),
        'warning': (index in extras) and not dangling,
        'dangling': dangling,
        'entities': bound,
        'live': live,
    }


def collect_relations(sketch, findings=None) -> list[RelationGlyph]:
    """Glyphs for every non-dimension constraint on ``sketch``.

    A two-entity relation yields one glyph per live named entity.
    Unregistered operands are kept on the row as Dangling; a
    relation with zero live operands has no chip.
    """
    if sketch is None:
        return []
    glyphs: list[RelationGlyph] = []
    constraints = list(getattr(sketch, 'constraints', ()) or ())
    extras = _redundant_extra_indices(constraints, findings)
    for index, expr in enumerate(constraints):
        fields = _constraint_fields(index, expr, constraints, extras, sketch)
        if fields is None:
            continue
        live = fields.pop('live')
        if not live:
            continue
        for entity in live:
            uv = _uv_of(entity)
            if uv is None:
                continue
            role = _entity_role(entity)
            if role == 'line':
                along, offset = _line_axes(entity)
            else:
                along, offset = (1.0, 0.0), (1.0, 1.0)
            glyphs.append(RelationGlyph(
                relation_id=fields['relation_id'],
                kind=fields['kind'],
                entity_name=_named(entity),
                entity_names=fields['entity_names'],
                lineno=fields['lineno'],
                warning=fields['warning'],
                letter=fields['letter'],
                title=fields['title'],
                anchor_uv=uv,
                role=role,
                stack_uv=along,
                offset_uv=offset,
                arg_index=fields['arg_index'],
                column=fields['column'],
                call_index=fields['call_index'],
                dangling=fields['dangling'],
                entities=fields['entities'],
                suppressed=False,
            ))
    return glyphs


def _rects_overlap(a, b, pad: float = 0.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw + pad <= bx
        or bx + bw + pad <= ax
        or ay + ah + pad <= by
        or by + bh + pad <= ay
    )


def _point_to_seg(px, py, x1, y1, x2, y2) -> float:
    dx, dy = x2 - x1, y2 - y1
    span2 = dx * dx + dy * dy
    if span2 < 1e-18:
        return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / span2))
    qx, qy = x1 + t * dx, y1 + t * dy
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5


def _rect_hits_stroke(rect, stroke, pad: float = 0.0) -> bool:
    """True when the chip square reaches the stroke (not the line AABB)."""
    _, x1, y1, x2, y2 = stroke
    rx, ry, rw, rh = rect
    cx, cy = rx + rw * 0.5, ry + rh * 0.5
    half = max(rw, rh) * 0.5
    return _point_to_seg(cx, cy, x1, y1, x2, y2) < half + pad


def _is_stroke(item) -> bool:
    return (
        isinstance(item, tuple)
        and len(item) == 5
        and item[0] == 'seg'
    )


def _blocked(rect, occupied, placed) -> bool:
    for other in occupied:
        if _is_stroke(other):
            if _rect_hits_stroke(rect, other):
                return True
            continue
        if _rects_overlap(rect, other, pad=1.0):
            return True
    for item in placed:
        if _rects_overlap(rect, item.rect(), pad=float(GLYPH_GAP_PX)):
            return True
    return False


def place_glyphs(
    glyphs,
    project,
    occupied=(),
    *,
    expand_ids=(),
    size: float = GLYPH_SIZE_PX,
    gap: float = GLYPH_GAP_PX,
) -> list[PlacedGlyph]:
    """Screen-space chips. Collapse a crowded stack to the first plus ``+n``."""
    if not glyphs:
        return []
    groups: dict[str, list[RelationGlyph]] = {}
    order: list[str] = []
    for glyph in glyphs:
        key = glyph.entity_name or f'@{glyph.relation_id}'
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(glyph)

    placed: list[PlacedGlyph] = []
    expand = {int(item) for item in expand_ids or ()}
    step = float(size) + float(gap)
    for key in order:
        group = groups[key]
        first = group[0]
        origin = project(first.anchor_uv)
        if origin is None:
            continue
        ox, oy = float(origin[0]), float(origin[1])
        if first.role == 'line':
            along = project((
                first.anchor_uv[0] + first.stack_uv[0] * 0.01,
                first.anchor_uv[1] + first.stack_uv[1] * 0.01,
            ))
            off = project((
                first.anchor_uv[0] + first.offset_uv[0] * 0.01,
                first.anchor_uv[1] + first.offset_uv[1] * 0.01,
            ))
            sx, sy = (1.0, 0.0)
            nx, ny = (0.0, -1.0)
            if along is not None:
                sx, sy = float(along[0]) - ox, float(along[1]) - oy
                span = (sx * sx + sy * sy) ** 0.5
                if span > 1e-9:
                    sx, sy = sx / span, sy / span
            if off is not None:
                nx, ny = float(off[0]) - ox, float(off[1]) - oy
                span = (nx * nx + ny * ny) ** 0.5
                if span > 1e-9:
                    nx, ny = nx / span, ny / span
            base = (ox + nx * (size * 0.5 + gap), oy + ny * (size * 0.5 + gap))
            stack = (sx, sy)
        else:
            base = (ox + size * 0.5 + gap, oy - size * 0.5 - gap)
            stack = (1.0, 0.0)

        slots = group
        collapsed = 0
        if first.relation_id not in expand and len(group) > 1:
            trial = []
            fits = True
            for index, glyph in enumerate(group[:GLYPH_STACK_MAX]):
                cx = base[0] + stack[0] * step * index
                cy = base[1] + stack[1] * step * index
                rect = (cx - size * 0.5, cy - size * 0.5, size, size)
                if _blocked(rect, occupied, placed + trial):
                    fits = False
                    break
                trial.append(PlacedGlyph(glyph=glyph, x=cx, y=cy, size=size))
            if fits:
                placed.extend(trial)
                continue
            collapsed = len(group) - 1
            slots = group[:1]

        for index, glyph in enumerate(slots[:GLYPH_STACK_MAX]):
            cx = base[0] + stack[0] * step * index
            cy = base[1] + stack[1] * step * index
            extra = collapsed if index == 0 else 0
            placed.append(PlacedGlyph(
                glyph=glyph, x=cx, y=cy, size=size,
                collapsed=extra, expanded=first.relation_id in expand,
            ))
    return placed


def hit_glyph(placed, x: float, y: float):
    """The chip under ``(x, y)``, last-drawn wins."""
    hit = None
    for item in placed or ():
        if item.contains(x, y):
            hit = item
    return hit


def partner_glyphs(placed, hit) -> list[PlacedGlyph]:
    """Every chip that belongs to the same relation as ``hit``."""
    if hit is None:
        return []
    rid = hit.relation_id
    return [item for item in placed or () if item.relation_id == rid]


@dataclass(frozen=True)
class RelationRow:
    """One Display/Delete Relations list row (one constraint, not one chip)."""

    relation_id: int
    kind: str
    title: str
    entity_names: tuple[str, ...]
    lineno: int
    warning: bool
    letter: str
    arg_index: int = 0
    column: int = -1
    call_index: int = -1
    dangling: bool = False
    entities: tuple[RelationEntity, ...] = ()
    suppressed: bool = False

    @property
    def status(self) -> str:
        if self.dangling:
            return STATUS_DANGLING
        if self.suppressed:
            return STATUS_SUPPRESSED
        if self.warning:
            return STATUS_OVER_DEFINING
        return STATUS_SATISFIED

    @property
    def caption(self) -> str:
        """``Parallel: L1, L3``, plus the K6 warning badge.

        Follows ``status``: Dangling wins, so a redundant extra
        that is also dangling keeps the name list and no ⚠.
        """
        text = tooltip_text(self)
        if self.status == STATUS_OVER_DEFINING:
            return f'{text} {WARNING_BADGE}'
        return text


def relation_identity(row) -> tuple:
    """Stable key for a chip or panel row. Not ``relation_id``.

    ``relation_id`` is the index in ``sketch.constraints`` and
    renumbers after delete, undo, or a hand edit. Kind, names, and
    the origin (line / column / call / arg) stay put.
    """
    kind = spec_relation_kind(getattr(row, 'kind', '') or '') or (
        getattr(row, 'kind', '') or '')
    names = tuple(getattr(row, 'entity_names', ()) or ())
    return (
        kind,
        names,
        int(getattr(row, 'lineno', 0) or 0),
        _origin_field_of(row, 'column', -1),
        _origin_field_of(row, 'call_index', -1),
        _origin_field_of(row, 'arg_index', 0),
    )


def _origin_field_of(obj, name: str, default: int = -1) -> int:
    raw = getattr(obj, name, default)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def unique_relations(glyphs) -> list[RelationRow]:
    """One row per ``relation_id``. Glyphs on both ends share an id."""
    rows: list[RelationRow] = []
    seen: set[int] = set()
    for glyph in glyphs or ():
        rid = _origin_field_of(glyph, 'relation_id', -1)
        if rid < 0 or rid in seen:
            continue
        seen.add(rid)
        kind = spec_relation_kind(getattr(glyph, 'kind', '') or '') or (
            getattr(glyph, 'kind', '') or '')
        names = tuple(getattr(glyph, 'entity_names', ()) or ())
        dangling = bool(getattr(glyph, 'dangling', False))
        entities = tuple(getattr(glyph, 'entities', ()) or ())
        if not entities:
            entities = tuple(
                RelationEntity(name=name, role='', missing=False)
                for name in names
            )
        rows.append(RelationRow(
            relation_id=rid,
            kind=kind,
            title=getattr(glyph, 'title', '') or relation_title(kind),
            entity_names=names,
            lineno=int(getattr(glyph, 'lineno', 0) or 0),
            warning=bool(getattr(glyph, 'warning', False)),
            letter=getattr(glyph, 'letter', '') or relation_letter(kind),
            arg_index=_origin_field_of(glyph, 'arg_index', 0),
            column=_origin_field_of(glyph, 'column', -1),
            call_index=_origin_field_of(glyph, 'call_index', -1),
            dangling=dangling,
            entities=entities,
            suppressed=bool(getattr(glyph, 'suppressed', False)),
        ))
    return rows


def list_relations(sketch, findings=None, *, source=None, placed=None) -> list[RelationRow]:
    """Rows for the sitting sketch. Dimensions are omitted; Fix is listed.

    A relation with any unregistered operand is listed as Dangling,
    even when it has no live chip.
    """
    if sketch is None:
        if source:
            from kenforma.ui.sketch_relation_edit import suppressed_relation_rows
            return suppressed_relation_rows(source, placed, None)
        return []
    rows: list[RelationRow] = []
    constraints = list(getattr(sketch, 'constraints', ()) or ())
    extras = _redundant_extra_indices(constraints, findings)
    for index, expr in enumerate(constraints):
        fields = _constraint_fields(index, expr, constraints, extras, sketch)
        if fields is None:
            continue
        fields.pop('live', None)
        rows.append(RelationRow(
            relation_id=fields['relation_id'],
            kind=fields['kind'],
            title=fields['title'],
            entity_names=fields['entity_names'],
            lineno=fields['lineno'],
            warning=fields['warning'],
            letter=fields['letter'],
            arg_index=fields['arg_index'],
            column=fields['column'],
            call_index=fields['call_index'],
            dangling=fields['dangling'],
            entities=fields['entities'],
            suppressed=False,
        ))
    if source:
        from kenforma.ui.sketch_relation_edit import suppressed_relation_rows
        rows.extend(suppressed_relation_rows(source, placed, sketch))
    rows.sort(key=relation_source_key)
    return rows


def type_filter_kinds() -> tuple[tuple[str, str], ...]:
    """``All types`` plus one row per shipped kind (14 items)."""
    return ((TYPE_ALL, ''),) + tuple(
        (title, kind) for kind, title in RELATION_TITLES.items()
    )


def status_filter_kinds() -> tuple[tuple[str, str], ...]:
    """``All statuses``, ``Over-defining``, ``Dangling``, ``Suppressed``."""
    return (
        (STATUS_ALL, ''),
        (STATUS_OVER_DEFINING, KIND_OVER_DEFINING),
        (STATUS_DANGLING, KIND_DANGLING),
        (STATUS_SUPPRESSED, KIND_SUPPRESSED),
    )


def default_scope(selected_names) -> str:
    """Selected when something is selected, otherwise All."""
    return SCOPE_SELECTED if selected_names else SCOPE_ALL


def empty_message(
    scope: str, kind: str = '', *, stale: bool = False, status: str = '',
) -> str:
    """Empty-list copy. Stale findings win over a filter-specific line."""
    if stale:
        return EMPTY_STALE
    status_key = status or (
        kind if kind in (KIND_OVER_DEFINING, KIND_DANGLING, KIND_SUPPRESSED)
        else '')
    if status_key == KIND_DANGLING:
        return EMPTY_DANGLING
    if status_key == KIND_SUPPRESSED:
        return EMPTY_SUPPRESSED
    if kind == KIND_OVER_DEFINING or status_key == KIND_OVER_DEFINING:
        return EMPTY_OVER_DEFINING
    if scope == SCOPE_SELECTED:
        return EMPTY_SELECTED
    return EMPTY_ALL


def delete_all_caption(count: int) -> str:
    """``Delete all`` or ``Delete all (N)`` when the list is not empty."""
    n = int(count)
    if n <= 0:
        return DELETE_ALL_LABEL
    return f'{DELETE_ALL_LABEL} ({n})'


def should_confirm_delete_all(
    count: int, kind: str = '', status: str = '',
) -> bool:
    """Confirm before Delete all clears any visible live row.

    Andrew 2026-10-23: ``Delete all (N)`` always asks, even though
    Ctrl+Z undoes. ``kind`` / ``status`` stay on the signature so
    existing callers keep working.
    """
    return int(count) > 0


def confirm_delete_all_message(count: int) -> str:
    return CONFIRM_DELETE_ALL.format(n=int(count))


def suppress_action_label(rows) -> str:
    """Restore when every selected row is already suppressed."""
    selected = tuple(rows or ())
    if selected and all(getattr(row, 'suppressed', False) for row in selected):
        return RESTORE_LABEL
    return SUPPRESS_LABEL


def suppress_action_tip(rows) -> str:
    if suppress_action_label(rows) == RESTORE_LABEL:
        return TIP_RESTORE
    return TIP_SUPPRESS


def holds_status_over_dof(text: str) -> bool:
    """Panel delete / suppress / restore keep the status bar over the DOF line.

    Auto-relations ``Added N relation(s)`` uses the same 3 s hold, then
    clears. Other ``Added …`` sentences (a new configuration, an
    annotation import) are not held.
    """
    line = text or ''
    if line.startswith((
        'Deleted ', 'Suppressed ', 'Restored ', 'Updated ', 'Replaced ',
    )):
        return True
    return line.startswith('Added ') and 'relation' in line


def panel_suppress_status(suppressed: int, restored: int) -> str:
    """One-undo Suppress / Unsuppress sentence."""
    n_on = int(suppressed)
    n_off = int(restored)
    total = n_on + n_off
    if n_on and n_off:
        return MSG_PANEL_SUPPRESS_MIXED.format(n=n_on, m=n_off)
    if n_on and not n_off:
        if n_on == 1:
            return MSG_PANEL_SUPPRESSED_ONE
        return MSG_PANEL_SUPPRESSED_MANY.format(n=n_on)
    if n_off and not n_on:
        if n_off == 1:
            return MSG_PANEL_RESTORED_ONE
        return MSG_PANEL_RESTORED_MANY.format(n=n_off)
    if total == 1:
        return MSG_PANEL_UPDATED_ONE
    return MSG_PANEL_UPDATED_MANY.format(n=total)


def panel_replaced_status(old: str, new: str) -> str:
    return MSG_PANEL_REPLACED.format(old=old, new=new)


def panel_suppress_refused_status(missed: int) -> str:
    """Whole-click Suppress refusal when any selected row cannot be written."""
    count = int(missed)
    if count <= 1:
        return MSG_PANEL_SUPPRESS_REFUSED_ONE
    return MSG_PANEL_SUPPRESS_REFUSED_MANY.format(m=count)


def relation_source_key(row) -> tuple:
    """Descending-safe source order: line, column, argument, call."""

    def _int(name, default):
        raw = getattr(row, name, default)
        if raw is None:
            return default
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default

    return (
        _int('lineno', 0),
        _int('column', -1),
        _int('arg_index', 0),
        _int('call_index', -1),
    )


def _with_status_mark(text: str) -> str:
    """Prefix ⚠ unless the sentence already carries a status mark."""
    line = str(text or '')
    if line.startswith('⚠') or line.startswith('✗'):
        return line
    return f'⚠ {line}'


def dof_remaining_status(dof: int) -> str:
    """Status-bar line for an edited sketch that still has DOF.

    Same words as Run / ``kenforma check`` (issue 3504).
    """
    from kenforma.runner import sketch_underconstrained_warning
    return _with_status_mark(sketch_underconstrained_warning(dof))


def overconstrained_status(n_redundant: int = 0) -> str:
    """Status-bar line for an over-defined sketch.

    Same words as Run / ``kenforma check``, including after undo.
    """
    from kenforma.runner import sketch_overconstrained_error
    return _with_status_mark(sketch_overconstrained_error(n_redundant))


def sketch_status_after_relation_edit(window) -> str:
    """Current sketch status after a panel or viewport relation edit.

    Prefers a live DOF jump / mixed line, then recomputes DOF for the
    sitting or editor sketch, then the last run. Never the Deleted
    sentence. Never plain ``OK`` when DOF > 0. A mixed-redundant
    session line uses the same over-defined sentence as Run.
    """
    viewport = getattr(window, '_viewport', None)
    session = getattr(viewport, '_dof', None) if viewport is not None else None
    line = str(getattr(session, 'status_line', '') or '')
    if line:
        from kenforma.ui.sketch_dof import is_mixed_warning_line
        if is_mixed_warning_line(line):
            return overconstrained_status()
        return line
    report = None
    current = getattr(session, 'current_report', None)
    if callable(current):
        try:
            report = current()
        except (AttributeError, RuntimeError, TypeError):
            report = None
    from_report = _dof_line_from_report(report)
    if from_report:
        return from_report
    sketch = _edited_sketch(window)
    if sketch is not None:
        from_sketch = _dof_line_from_sketch(sketch)
        if from_sketch:
            return from_sketch
    result = getattr(window, '_sketch_run', None)
    bar = getattr(window, '_statusbar', None)
    if result is None:
        result = getattr(bar, '_last_result', None)
    return _dof_line_from_result(result)


def _dof_line_from_report(report) -> str:
    if report is None:
        return ''
    from kenforma.solver.config import ConstraintSystemStatus
    # Over-defined wins, the same way the canvas chip does, even when
    # leftover DOF remains (ISSUE_OVERDEFINED is 9 and OVERCONSTRAINED).
    if getattr(report, 'status', None) is ConstraintSystemStatus.OVERCONSTRAINED:
        return overconstrained_status()
    total = getattr(report, 'total_dof', None)
    if isinstance(total, int) and total > 0:
        return dof_remaining_status(total)
    by_id = getattr(report, 'by_id', None) or {}
    unknown = 0
    for entry in by_id.values():
        if getattr(entry, 'state', None) is ConstraintSystemStatus.UNKNOWN:
            unknown += 1
    if unknown:
        n = total if isinstance(total, int) and total >= 0 else 0
        return f'{n} DOF left · {unknown} unknown'
    return ''


def _dof_line_from_sketch(sketch) -> str:
    try:
        from kenforma.solver import entity_dof
        report = entity_dof(sketch)
    except Exception:
        return ''
    return _dof_line_from_report(report)


#: Word ``dof`` (not ``dofs`` in a path) or ``degree`` (the product line).
_WARNING_NAMES_DOF = re.compile(r'(?i)(?:degree|\bdof\b)')


def _dof_line_from_result(result) -> str:
    if result is None:
        return ''
    for message in getattr(result, 'errors', ()) or ():
        text = str(message)
        if 'overconstrained' in text.lower():
            return _with_status_mark(text)
    total = 0
    for sr in getattr(result, 'sketch_results', ()) or ():
        dof = getattr(sr, 'dof', 0)
        try:
            total += int(dof or 0)
        except (TypeError, ValueError):
            continue
    if total > 0:
        return dof_remaining_status(total)
    unknown = 0
    for sr in getattr(result, 'sketch_results', ()) or ():
        unknown += int(getattr(sr, 'unknown_entities', 0) or 0)
    if unknown:
        return f'0 DOF left · {unknown} unknown'
    for message in getattr(result, 'warnings', ()) or ():
        text = str(message)
        if _WARNING_NAMES_DOF.search(text):
            return text if text.startswith('⚠') else f'⚠ {text}'
    return ''


def _edited_sketch(window):
    sitting = getattr(window, '_sitting_live_sketch', None)
    if callable(sitting):
        try:
            sketch = sitting()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            sketch = None
        if _is_sketch(sketch):
            return sketch
    return _sketch_from_editor(window)


def _is_sketch(sketch) -> bool:
    if sketch is None or isinstance(sketch, str):
        return False
    return hasattr(sketch, 'constraints') or hasattr(sketch, '_lines')


def _sketch_from_editor(window):
    editor = getattr(window, '_editor', None)
    if editor is None:
        return None
    try:
        source = editor.text()
    except (AttributeError, RuntimeError, TypeError):
        return None
    if not str(source or '').strip():
        return None
    try:
        from kenforma.units import execute_kenforma_source
        namespace = execute_kenforma_source(source)
    except Exception:
        return None
    part = namespace.get('part') if isinstance(namespace, dict) else None
    if part is None:
        return None
    from kenforma.ui.sketch_dof import sitting_sketch

    viewport = getattr(window, '_viewport', None)
    placed = getattr(viewport, 'sketch_plane', None) if viewport is not None else None
    feature = None
    pin = getattr(window, '_sitting_feature_pin', None)
    if callable(pin):
        try:
            feature = pin()
        except (AttributeError, RuntimeError, TypeError):
            feature = None
    if placed is not None:
        sketch = sitting_sketch(part, placed, feature=feature)
        if _is_sketch(sketch):
            return sketch
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        sketch = (getattr(feat, 'params', None) or {}).get('sketch')
        if _is_sketch(sketch):
            return sketch
    try:
        from kenforma.runner import build_idle_sketch_map
        idle = build_idle_sketch_map(namespace, part)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        idle = {}
    for sketch in (idle or {}).values():
        if _is_sketch(sketch):
            return sketch
    return None


def panel_deleted_status(n: int, skipped: int = 0) -> str:
    """Panel Delete / Delete all status. Singular is ``Deleted 1 relation.``

    A skip-and-count partial uses the Lead form
    ``... N could not be removed`` (no Ctrl+Z suffix).
    """
    count = int(n)
    missed = int(skipped)
    if missed:
        if count == 1:
            return MSG_PANEL_PARTIAL_ONE.format(m=missed)
        return MSG_PANEL_PARTIAL_MANY.format(n=count, m=missed)
    if count == 1:
        return MSG_PANEL_DELETED_ONE
    return MSG_PANEL_DELETED_MANY.format(n=count)


def selected_entity_names(viewport) -> frozenset[str]:
    """Names the Selected scope filters on: glyph and overlay picks."""
    names: set[str] = set()
    if viewport is None:
        return frozenset()
    rel = getattr(viewport, 'selected_relation', None)
    if rel is not None:
        names.update(getattr(rel, 'entity_names', ()) or ())
        one = getattr(rel, 'entity_name', '') or ''
        if one:
            names.add(str(one))
    for item in getattr(viewport, 'selected_overlay_lines', ()) or ():
        for attr in ('write_name', 'name', 'kernel_name'):
            value = getattr(item, attr, '') or ''
            if value:
                names.add(str(value))
    return frozenset(names)


def _status_is_over_defining(value: str) -> bool:
    return value in (KIND_OVER_DEFINING, STATUS_OVER_DEFINING)


def _status_is_dangling(value: str) -> bool:
    return value in (KIND_DANGLING, STATUS_DANGLING)


def _status_is_suppressed(value: str) -> bool:
    return value in (KIND_SUPPRESSED, STATUS_SUPPRESSED)


def _status_kind_is_sentinel(value: str) -> bool:
    return (
        _status_is_over_defining(value)
        or _status_is_dangling(value)
        or _status_is_suppressed(value)
    )


def filter_relations(
    rows,
    *,
    scope: str = SCOPE_ALL,
    selected_names=(),
    kind: str = '',
    status: str = '',
) -> list[RelationRow]:
    """Apply scope, Status, and type filters (AND).

    ``Over-defining`` keeps rows whose ``warning`` flag is set — the
    same K6 ``redundant`` extras the glyph already paints. A
    contradiction is not a warning (K6b) and does not appear here.
    ``kind=over_defining`` remains as the pre-status-filter form.
    ``Suppressed`` keeps rows whose ``suppressed`` flag is set.
    """
    wanted = {str(name) for name in selected_names or () if name}
    over = _status_is_over_defining(status) or _status_is_over_defining(kind)
    dangling = _status_is_dangling(status) or _status_is_dangling(kind)
    suppressed = _status_is_suppressed(status) or _status_is_suppressed(kind)
    type_kind = '' if _status_kind_is_sentinel(kind) else kind
    out: list[RelationRow] = []
    for row in rows or ():
        if dangling and not getattr(row, 'dangling', False):
            continue
        if suppressed and not getattr(row, 'suppressed', False):
            continue
        if over and not getattr(row, 'warning', False):
            continue
        if type_kind and row.kind != type_kind:
            continue
        if scope == SCOPE_SELECTED:
            if not wanted or not (set(row.entity_names) & wanted):
                continue
        out.append(row)
    return out


@dataclass(frozen=True)
class AutoRelationProposal:
    """One inferred relation the preview can tick before Apply."""

    kind: str
    names: tuple[str, ...]
    residual: float = 0.0
    _entities: tuple = field(default=(), compare=False, hash=False, repr=False)
    _labels: tuple[str, ...] = field(
        default=(), compare=False, hash=False, repr=False)

    @property
    def title(self) -> str:
        return relation_title(self.kind)

    @property
    def entity_names(self) -> tuple[str, ...]:
        return self._labels or self.names

    @property
    def caption(self) -> str:
        return tooltip_text(self)

    @property
    def key(self) -> tuple:
        return (self.kind, self.names)


def _entity_label(entity, ordinal: int = 0) -> str:
    """Preview name: ``P0`` or ``Line (line 12)`` for unnamed geometry."""
    name = _named(entity)
    if name:
        return name
    kind = _entity_role(entity)
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    return f'{kind.capitalize()} (line {lineno})'


def _entity_key_name(entity, ordinal: int = 0) -> str:
    """Stable unique key. Named entities keep their name.

    Unnamed keys are ``'<kind>@<lineno>#<ordinal>'`` so two entities
    with ``lineno`` 0 do not collide.
    """
    name = _named(entity)
    if name:
        return name
    kind = _entity_role(entity)
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    return f'{kind}@{lineno}#{int(ordinal)}'


def _proposal_identity(entities) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(keys, labels)`` for one proposal's entities."""
    keys = []
    labels = []
    for index, entity in enumerate(entities or ()):
        keys.append(_entity_key_name(entity, index))
        labels.append(_entity_label(entity, index))
    return tuple(keys), tuple(labels)


def propose_auto_relations(sketch) -> tuple[AutoRelationProposal, ...]:
    """Engine proposals in priority order, including unnamed geometry."""
    if sketch is None:
        return ()
    from kenforma.sketch._autoconstrain import _infer_relations

    found: list[AutoRelationProposal] = []
    for item in _infer_relations(sketch):
        entities = tuple(getattr(item, 'entities', ()) or ())
        names, labels = _proposal_identity(entities)
        if not names and not entities:
            continue
        found.append(AutoRelationProposal(
            kind=str(getattr(item, 'kind', '') or ''),
            names=names,
            residual=float(getattr(item, 'residual', 0.0) or 0.0),
            _entities=entities,
            _labels=labels,
        ))
    return tuple(found)


def selected_auto_relations(proposals, unticked=()) -> tuple[AutoRelationProposal, ...]:
    """Keep ticked proposals. ``unticked`` is keys or proposals to drop."""
    skip = set()
    for item in unticked or ():
        if isinstance(item, AutoRelationProposal):
            skip.add(item.key)
        else:
            skip.add(item)
    return tuple(item for item in proposals or () if item.key not in skip)


def auto_relations_status(
    n: int, dof=None, *, overconstrained: bool = False,
    diagnosis_unknown: bool = False,
) -> str:
    """Apply sentence, then the DOF chip when the result is known.

    A failed overconstraint check is ``diagnosis_unknown``, not
    ``overconstrained=False``. That is unknown / warn, not "not
    over-defined".
    """
    count = int(n)
    if count <= 0:
        return MSG_AUTO_NONE_TICKED
    if count == 1:
        prefix = MSG_AUTO_ADDED_ONE
    else:
        prefix = MSG_AUTO_ADDED_MANY.format(n=count)
    if overconstrained:
        return f'{prefix} {overconstrained_status()}'
    if diagnosis_unknown:
        return f'{prefix} {MSG_AUTO_DIAGNOSIS_UNKNOWN}'
    if isinstance(dof, int) and dof > 0:
        return f'{prefix} {dof_remaining_status(dof)}'
    return prefix


#: Part feature methods stripped before the sitting sketch is evaluated.
#: The preview must not rebuild solids or write STEP / IGES / STL.
_SKIP_FEATURE_ATTRS = frozenset({
    'extrude', 'cut_extrude', 'rib', 'revolve', 'cut_revolve',
    'sweep', 'cut_sweep', 'helix', 'polyline_path', 'loft',
    'fillet', 'chamfer', 'shell', 'draft', 'thicken',
    'offset_face', 'delete_face', 'move_face', 'rotate_face',
    'mirror', 'pattern_linear', 'pattern_circular',
    'union', 'difference', 'intersection', 'smooth_union',
    'import_step', 'import_iges',
    'hole', 'thread_hole', 'thread_bolt',
    'sae_port', 'oring_groove', 'oring_groove_radial', 'flange',
    'set_pose',
})
_SKIP_EXPORT_NAMES = frozenset({
    'export_step', 'export_iges', 'export_stl',
})
_SK_GEOM_ATTRS = frozenset({
    'point', 'line', 'arc', 'circle', 'ellipse', 'polyline',
    'construction',
})


def auto_relations_digest(source: str) -> str:
    """Stable hash of the editor buffer used to detect a stale preview."""
    return hashlib.sha256((source or '').encode('utf-8')).hexdigest()


def _is_skipped_call(node) -> bool:
    import ast

    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id in _SKIP_EXPORT_NAMES:
        return True
    if isinstance(func, ast.Attribute):
        if func.attr in _SKIP_EXPORT_NAMES or func.attr in _SKIP_FEATURE_ATTRS:
            return True
    return False


def _is_skipped_stmt(stmt) -> bool:
    """True when a top-level feature / export statement should be stripped.

    Stripping is top-level only, and that is deliberate: a nested
    ``part.extrude`` / ``export_step`` inside ``if`` / ``for`` / ``with``
    stays in the preview eval. Nested bodies are not rewritten.
    """
    import ast

    if isinstance(stmt, ast.Expr) and _is_skipped_call(stmt.value):
        return True
    if isinstance(stmt, ast.Assign) and _is_skipped_call(stmt.value):
        return True
    if isinstance(stmt, ast.AnnAssign) and _is_skipped_call(stmt.value):
        return True
    return False


def source_without_side_effects(source: str) -> str:
    """Drop feature / export calls so only the sitting sketch can run."""
    import ast

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    tree.body = [stmt for stmt in tree.body if not _is_skipped_stmt(stmt)]
    return ast.unparse(tree)


def _source_stripped_feature_calls(source: str) -> bool:
    """True when a top-level feature / export call would be dropped."""
    import ast

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    return any(_is_skipped_stmt(stmt) for stmt in tree.body)


#: Face-registry methods that raise ``KeyError`` for a missing handle.
_FACE_REGISTRY_FUNCS = frozenset({
    'get', 'get_active', 'find', 'by_alias', 'has',
    'transition', 'set_alias', 'clear_alias', 'set_color',
})


def _keyerror_from_face_lookup(exc) -> bool:
    """True when ``exc`` was raised from ``plane_from_face`` or the registry."""
    import traceback

    for frame in traceback.extract_tb(exc.__traceback__):
        name = frame.name
        if name in ('plane_from_face', 'named_face'):
            return True
        filename = (frame.filename or '').replace('\\', '/')
        if name in _FACE_REGISTRY_FUNCS and filename.endswith(
                'geometry/registry.py'):
            return True
    return False


def _is_stripped_context_error(exc, placed) -> bool:
    """True when the failure is a missing solid after feature-call strip.

    ``plane_from_face`` on a stripped ``part.extrude`` raises
    ``KeyError`` (the face handle), ``FeatureBuildError``, or
    ``FaceNotActiveError``. A ``SyntaxError`` or other user error
    is not this. A ``KeyError`` counts only when it is raised from
    ``plane_from_face`` or the face registry.
    """
    from kenforma.export.step import FeatureBuildError
    from kenforma.geometry.registry import FaceNotActiveError

    if isinstance(exc, (FeatureBuildError, FaceNotActiveError)):
        return True
    if not isinstance(exc, KeyError):
        return False
    if getattr(placed, 'kind', '') != 'face':
        return False
    return _keyerror_from_face_lookup(exc)


def _fallback_if_stripped_context(exc, source, placed, fallback):
    """Last-run sketch only when strip hid the face, else ``None``."""
    if not _is_sketch(fallback):
        return None
    if not _source_stripped_feature_calls(source):
        return None
    if not _is_stripped_context_error(exc, placed):
        return None
    return fallback


def _resolve_live_sketch(source: str, placed, fallback=None):
    """``(sketch_or_Refusal, used_fallback)`` for one sitting-sketch eval."""
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_relation_delete import sitting_sketch_function
    from kenforma.units import execute_kenforma_source

    target = sitting_sketch_function(source, placed)
    if isinstance(target, Refusal) or target is None:
        if target is None or getattr(target, 'error_code', '') == ERROR_NO_SKETCH:
            return Refusal(
                MSG_AUTO_NO_SKETCH, MSG_AUTO_NO_SKETCH_FIX,
                error_code=ERROR_NO_SKETCH), False
        return target, False
    try:
        namespace = execute_kenforma_source(source_without_side_effects(source))
    except Exception as exc:
        found = _fallback_if_stripped_context(exc, source, placed, fallback)
        if found is not None:
            return found, True
        return Refusal(
            str(exc) or 'The file did not run.',
            'Fix the file, then add relations automatically.'), False
    func = namespace.get(getattr(target, 'name', '')) if isinstance(
        namespace, dict) else None
    if not callable(func):
        return Refusal(
            MSG_AUTO_NO_SKETCH, MSG_AUTO_NO_SKETCH_FIX,
            error_code=ERROR_NO_SKETCH), False
    try:
        sketch = func()
    except Exception as exc:
        return Refusal(
            str(exc) or 'The sketch did not run.',
            'Fix the sketch, then add relations automatically.'), False
    if _is_sketch(sketch):
        return sketch, False
    return Refusal(
        MSG_AUTO_NO_SKETCH, MSG_AUTO_NO_SKETCH_FIX,
        error_code=ERROR_NO_SKETCH), False


def live_sketch_from_source(source: str, placed, fallback=None):
    """Execute the sitting sketch function, or a Refusal.

    Runs the current editor text, not a last-run part. Feature and
    export calls are stripped so this is one bounded eval. When that
    stripped run fails because the face context is gone —
    ``plane_from_face`` after ``pad = part.extrude(...)`` — fall back
    to ``fallback`` (the last-run sitting sketch). A ``SyntaxError``
    or other user error in the editor refuses with that error.
    """
    sketch, _used = _resolve_live_sketch(source, placed, fallback=fallback)
    return sketch


def _would_need_fallback(source, placed, fallback) -> bool:
    """True when a face sketch can only rebuild via the last-run fallback."""
    if not _is_sketch(fallback):
        return False
    if getattr(placed, 'kind', '') != 'face':
        return False
    if not _source_stripped_feature_calls(source):
        return False
    from kenforma.units import execute_kenforma_source

    try:
        execute_kenforma_source(source_without_side_effects(source))
    except Exception as exc:
        return _is_stripped_context_error(exc, placed)
    return False


def _is_sk_geom_call(call) -> bool:
    import ast

    if not isinstance(call, ast.Call):
        return False
    func = call.func
    return (
        isinstance(func, ast.Attribute)
        and isinstance(func.value, ast.Name)
        and func.value.id == 'sk'
        and (
            func.attr in _SK_GEOM_ATTRS
            or str(func.attr).startswith('curve_')
        )
    )


def _store_names_in(target) -> tuple[str, ...]:
    """Names stored by an ``Assign`` target, including nested tuples."""
    import ast

    if isinstance(target, ast.Name):
        return (target.id,)
    names = []
    for node in ast.walk(target):
        if isinstance(node, ast.Name) and isinstance(
                getattr(node, 'ctx', None), ast.Store):
            names.append(node.id)
    return tuple(names)


def _entity_bindings(func_node) -> dict[str, str]:
    """Kernel entity name → the Python variable that constructs it.

    A hand-written ``L1 = sk.line(..., name='bottom')`` binds ``bottom``,
    not an entity auto-named ``L1``. A later ``right = sk.line(...,
    name='L1')`` is the binding for ``L1``. If ``L1`` is stored again
    (``L1 = top``), that binding is dropped and the write falls
    through to ``sk.get_entity``. Unbound names do the same. A rebind
    inside nested ``if`` / ``for`` / ``while`` / ``with`` / ``try``
    bodies is a later store (``ast.walk`` over Assign targets).
    """
    import ast

    from kenforma.ui.sketch_constraint import _bound_call, _kw_name
    from kenforma.ui.sketch_emit import _auto_names_in

    autos = _auto_names_in(func_node)
    last_store: dict[str, int] = {}
    counter = 0
    for node in ast.walk(func_node):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                for name in _store_names_in(target):
                    last_store[name] = counter
            counter += 1
        elif isinstance(node, ast.AnnAssign) and isinstance(
                node.target, ast.Name):
            last_store[node.target.id] = counter
            counter += 1
    bindings: dict[str, str] = {}
    counter = 0
    for node in ast.walk(func_node):
        is_ann = (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name))
        if not (isinstance(node, ast.Assign) or is_ann):
            continue
        bound, call = _bound_call(node)
        if bound and _is_sk_geom_call(call):
            if last_store.get(bound, counter) <= counter:
                named = _kw_name(call, 'name')
                auto = autos.get(int(getattr(call, 'lineno', 0) or 0), '')
                entity = named or auto
                if entity:
                    bindings[entity] = bound
        counter += 1
    return bindings


def _write_ref(name: str, bindings: dict[str, str]) -> str:
    if name == 'origin':
        return 'sk.origin'
    bound = bindings.get(name, '')
    if bound:
        return bound
    return f'sk.get_entity({name!r})'


def _constrain_line(kind: str, refs: Sequence[str]) -> str:
    if len(refs) == 1:
        return f'sk.constrain(sk.{kind}({refs[0]}))'
    return f'sk.constrain(sk.{kind}({refs[0]}, {refs[1]}))'


def _recheck_proposals(source: str, placed, chosen, fallback=None):
    """Keep ticked proposals that the current source still infers."""
    from kenforma.ui.picking import Refusal

    sketch = live_sketch_from_source(source, placed, fallback=fallback)
    if isinstance(sketch, Refusal) or not _is_sketch(sketch):
        return sketch if isinstance(sketch, Refusal) else Refusal(
            EMPTY_AUTO_RELATIONS,
            'The file changed since the preview; infer again.')
    fresh = {item.key for item in propose_auto_relations(sketch)}
    return tuple(item for item in chosen if item.key in fresh)


def _diagnose_edited(source: str, placed, fallback=None) -> tuple:
    """``(dof, overconstrained)`` from one sitting-sketch eval.

    ``overconstrained`` is ``True``, ``False``, or ``None`` when the
    check did not run. ``None`` must not be reported as not
    over-defined. ``fallback`` is the last-run sitting sketch, the
    same object infer uses when strip hides a ``plane_from_face``.
    When the sketch comes from that fallback, return ``(None, None)``
    so the status is unknown rather than the pre-apply last-run DOF.
    """
    from kenforma.solver import ConstraintSystemStatus, diagnose_sketch

    sketch, used_fallback = _resolve_live_sketch(
        source, placed, fallback=fallback)
    if used_fallback or not _is_sketch(sketch):
        return None, None
    dof = None
    try:
        dof = int(sketch.degrees_of_freedom())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        dof = None
    try:
        over = diagnose_sketch(sketch) is ConstraintSystemStatus.OVERCONSTRAINED
    except Exception:
        over = None
    return dof, over


def _geom_call_records(func_node) -> list[tuple]:
    """``(kernel_name, call, attr, has_name_kw)`` in source order."""
    from kenforma.ui.sketch_constraint import _kw_name
    from kenforma.ui.sketch_emit import _geom_calls_in

    found: list[tuple] = []
    for name, call in _geom_calls_in(func_node):
        found.append((
            name, call, getattr(call.func, 'attr', ''),
            bool(_kw_name(call, 'name'))))
    return found


def _source_line_stripped(source: str, lineno: int) -> str:
    lines = (source or '').splitlines()
    if lineno < 1 or lineno > len(lines):
        return ''
    return lines[lineno - 1].lstrip()


def _overlay_starter(overlay) -> str:
    from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine

    if isinstance(overlay, OverlayLine):
        return 'sk.line('
    if isinstance(overlay, OverlayCircle) and getattr(overlay, 'kind', '') == 'arc':
        return 'sk.arc('
    if isinstance(overlay, OverlayCircle):
        return 'sk.circle('
    return 'sk.point('


def _overlay_role(overlay) -> str:
    from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine

    if isinstance(overlay, OverlayLine):
        return 'line'
    if isinstance(overlay, OverlayCircle) and getattr(overlay, 'kind', '') == 'arc':
        return 'arc'
    if isinstance(overlay, OverlayCircle):
        return 'circle'
    return 'point'


def _call_already_bound(source: str, overlay) -> bool:
    starter = _overlay_starter(overlay)
    lineno = int(getattr(overlay, 'lineno', 0) or 0)
    stripped = _source_line_stripped(source, lineno)
    if not stripped:
        return False
    return (not stripped.startswith(starter)
            and f' = {starter}' in stripped)


def _overlay_for_entity(entity, func_node):
    """Overlay stand-in for ``_bind_entity_name``, or ``None``."""
    from kenforma.ui.sketch_constraint import (
        OverlayCircle, OverlayLine, OverlayPoint,
    )

    if isinstance(entity, (OverlayLine, OverlayPoint, OverlayCircle)):
        return entity
    role = _entity_role(entity)
    kernel = _named(entity)
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    attr = ''
    if func_node is not None:
        for name, call, call_attr, _has_kw in _geom_call_records(func_node):
            if kernel and name == kernel:
                lineno = int(getattr(call, 'lineno', 0) or 0)
                attr = call_attr
                break
    if role == 'line' or attr == 'line':
        return OverlayLine(
            name='', start_name='', end_name='', lineno=lineno)
    if role == 'arc' or attr == 'arc':
        return OverlayCircle(
            name='', center_name='', kind='arc', lineno=lineno)
    if role == 'circle' or attr == 'circle':
        return OverlayCircle(
            name='', center_name='', kind='circle', lineno=lineno)
    if role == 'point' or attr == 'point':
        return OverlayPoint(name='', lineno=lineno)
    if lineno:
        return OverlayLine(
            name='', start_name='', end_name='', lineno=lineno)
    return None


def _enclosing_line_overlay(func_node, entity, source: str):
    """Bare ``sk.line(`` that wraps an inline unnamed point, if any."""
    from kenforma.ui.sketch_constraint import OverlayLine

    overlay = _overlay_for_entity(entity, func_node)
    lineno = int(getattr(overlay, 'lineno', 0) or 0) if overlay else 0
    if lineno and _source_line_stripped(source, lineno).startswith('sk.line('):
        return OverlayLine(
            name='', start_name='', end_name='', lineno=lineno)
    return None


def _bind_proposal_refs(text, target, part, placed, item, used):
    """Write refs for one proposal, binding unnamed calls.

    On skip, ``refs`` is ``None`` and the last value is ``SKIP_UNNAMED``
    or ``SKIP_EDIT`` (re-parse / bind / role failure).
    """
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_constraint import _bind_entity_name, _reparse_sitting

    entities = tuple(getattr(item, '_entities', ()) or ())
    names = tuple(getattr(item, 'names', ()) or ())
    kind = str(getattr(item, 'kind', '') or '')
    if not kind:
        return None, text, target, used, SKIP_UNNAMED
    if not entities:
        if not names:
            return None, text, target, used, SKIP_UNNAMED
        bindings = _entity_bindings(target)
        refs = tuple(_write_ref(name, bindings) for name in names)
        return refs, text, target, used, None

    refs = []
    for entity in entities:
        kernel = _named(entity)
        bindings = _entity_bindings(target)
        if kernel and (kernel in bindings or kernel == 'origin'):
            refs.append(_write_ref(kernel, bindings))
            continue
        overlay = _overlay_for_entity(entity, target)
        role = _entity_role(entity)
        bind_overlay = overlay
        starter = _overlay_starter(overlay) if overlay is not None else ''
        lineno = int(getattr(overlay, 'lineno', 0) or 0) if overlay else 0
        stripped = _source_line_stripped(text, lineno)
        if overlay is None or lineno < 1 or not stripped.startswith(starter):
            enclosing = _enclosing_line_overlay(target, entity, text)
            if enclosing is not None:
                bind_overlay = enclosing
            elif kernel:
                refs.append(_write_ref(kernel, bindings))
                continue
            else:
                return None, text, target, used, SKIP_UNNAMED
        if bind_overlay is not None and _call_already_bound(text, bind_overlay):
            if kernel:
                refs.append(_write_ref(kernel, _entity_bindings(target)))
            else:
                return None, text, target, used, SKIP_EDIT
            continue
        bound, text, target, used = _bind_entity_name(
            text, target, bind_overlay, used)
        if isinstance(bound, Refusal):
            if kernel:
                refs.append(_write_ref(kernel, _entity_bindings(target)))
                continue
            return None, text, target, used, SKIP_EDIT
        try:
            _, target = _reparse_sitting(text, part, placed)
        except SyntaxError:
            return None, text, target, used, SKIP_EDIT
        if target is None:
            return None, text, target, used, SKIP_EDIT
        if _overlay_role(bind_overlay) == role:
            refs.append(bound)
        elif kernel:
            refs.append(_write_ref(kernel, _entity_bindings(target)))
        else:
            return None, text, target, used, SKIP_EDIT
    return tuple(refs), text, target, used, None


def apply_auto_relations(
    source: str, placed, proposals, *, preview_digest=None, fallback=None,
) -> object:
    """One ``SourceEdit`` that writes the ticked proposals, or a Refusal.

    When ``preview_digest`` does not match the current source, proposals
    are inferred again and only still-valid ticks are written.
    ``fallback`` is the last-run sitting sketch, used only when the
    stripped editor eval cannot rebuild a sketch-on-face. A face
    sketch that can only use that fallback after the digest moved
    refuses rather than writing from the stale last-run sketch.
    Unnamed entities are bound with ``_bind_entity_name`` before the
    constrain lines are written.
    """
    import ast

    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_constraint import _sitting_function
    from kenforma.ui.sketch_draw import can_author
    from kenforma.ui.sketch_emit import (
        RESERVED_SKETCH_DATUM_NAMES, SourceEdit, _append_to_sketch,
        _parse, _part_name,
    )
    from kenforma.ui.sketch_plane_command import text_change_span

    chosen = tuple(proposals or ())
    if not chosen:
        return Refusal(
            MSG_AUTO_NONE_TICKED,
            'Tick at least one inferred relation, then Apply.')
    if (
        preview_digest
        and preview_digest != auto_relations_digest(source)
    ):
        if _would_need_fallback(source, placed, fallback):
            return Refusal(MSG_AUTO_STALE_RUN)
        chosen = _recheck_proposals(
            source, placed, chosen, fallback=fallback)
        if isinstance(chosen, Refusal):
            return chosen
        if not chosen:
            return Refusal(
                EMPTY_AUTO_RELATIONS,
                'The file changed since the preview; infer again.')
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then add relations automatically.')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add relations to.',
            'Open the part file — the one with part = Part(...) — '
            'and add relations there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(
            MSG_AUTO_NO_SKETCH, MSG_AUTO_NO_SKETCH_FIX,
            error_code=ERROR_NO_SKETCH)
    used = set(RESERVED_SKETCH_DATUM_NAMES)
    text = source
    calls = []
    skipped_unnamed = 0
    skipped_edit = 0
    for item in chosen:
        kind = str(getattr(item, 'kind', '') or '')
        names = tuple(getattr(item, 'names', ()) or ())
        entities = tuple(getattr(item, '_entities', ()) or ())
        if not kind or not (names or entities):
            return Refusal(
                MSG_AUTO_NONE_TICKED,
                'Tick at least one inferred relation, then Apply.')
        refs, text, target, used, reason = _bind_proposal_refs(
            text, target, part, placed, item, used)
        if refs is None:
            if reason == SKIP_EDIT:
                skipped_edit += 1
            else:
                skipped_unnamed += 1
            continue
        calls.append(_constrain_line(kind, refs))
    notes = []
    if skipped_unnamed:
        notes.append(MSG_AUTO_SKIPPED_UNNAMED.format(m=skipped_unnamed))
    if skipped_edit:
        notes.append(MSG_AUTO_SKIPPED_EDIT.format(m=skipped_edit))
    skipped_note = ' '.join(notes)
    if not calls:
        if skipped_note:
            return Refusal(skipped_note)
        return Refusal(
            MSG_AUTO_NONE_TICKED,
            'Tick at least one inferred relation, then Apply.')
    text, call_line = _append_to_sketch(text, target, calls)
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            'The edited file would not parse; nothing was added.',
            'Add those relations by hand.')
    dof, overconstrained = _diagnose_edited(
        text, placed, fallback=fallback)
    summary = auto_relations_status(
        len(calls), dof,
        overconstrained=overconstrained is True,
        diagnosis_unknown=overconstrained is None,
    )
    if skipped_note:
        summary = f'{summary} {skipped_note}'
    span = text_change_span(source, text)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
        edits=(span,) if span is not None else (),
        base=source,
    )
