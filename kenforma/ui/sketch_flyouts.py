"""Line / Rectangle / Circle / Arc / Move Entities flyouts and last-used QSettings memory."""

from __future__ import annotations

DISABLED_TIP = 'Not in this build yet'
SKETCH_FIRST_TIP = 'Edit a sketch first'
TIP_INFINITE_LINE = 'Infinite Line: click a point, then a direction'
STATUS_INFINITE_LINE = (
    'Infinite Line: click a point, then a direction. Esc cancels.')
HINT_INFINITE_LINE_POINT = 'Infinite Line: click a point.'
HINT_INFINITE_LINE_DIR = 'Infinite Line: click a direction.'
FAMILY_LABELS = {
    'line': 'Line', 'rectangle': 'Rectangle', 'circle': 'Circle', 'arc': 'Arc',
    'move': 'Move Entities', 'text': 'Text',
}
#: Family names sit under the icon at the default 1400 px window.
#: Below that the flyouts go icon-only so 1280 keeps Relations /
#: Construction on the Sketch bar and 1024 keeps Search on primary.
FLYOUT_LABEL_MIN_WIDTH = 1400
SETTING = {
    'line': 'sketchLineTool',
    'rectangle': 'sketchRectangleTool',
    'circle': 'sketchCircleTool',
    'arc': 'sketchArcTool',
    'move': 'sketchMoveTool',
    'text': 'sketchTextTool',
}
DEFAULTS = {
    'line': 'line', 'rectangle': 'rectangle', 'circle': 'circle', 'arc': 'arc',
    'move': 'move', 'text': 'text',
}
TIP_TEXT = 'Text: click the insertion point, or pick a curve to follow'
STATUS_TEXT = (
    'Text: click the insertion point, or pick a sketch curve to follow. '
    'Esc cancels.')

# tool, label, glyph, tooltip, disabled
_LINE = (
    ('line', 'Line', 'sketch_line',
     'Line: click-click or drag a line', False),
    ('centerline', 'Centerline', 'sketch_centerline',
     'Centerline: draw a construction line (features ignore it)', False),
    ('midpoint_line', 'Midpoint Line', 'sketch_midpoint_line',
     'Midpoint Line: click the midpoint, then an endpoint', False),
    ('jog_line', 'Jog Line', 'sketch_jog_line',
     'Jog Line: pick a line, click the start, then drag the jog', False),
    ('infinite_line', 'Infinite Line', 'sketch_centerline',
     TIP_INFINITE_LINE, False),
)
_RECT = (
    ('rectangle', 'Corner Rectangle', 'sketch_rectangle',
     'Corner Rectangle: click-drag a corner to the opposite corner', False),
    ('center_rectangle', 'Center Rectangle', 'sketch_center_rectangle',
     'Center Rectangle: click the centre, then a corner', False),
    ('three_point_corner_rectangle', '3 Point Corner Rectangle',
     'sketch_three_point_corner_rectangle',
     '3 Point Corner Rectangle: first edge, then the width', False),
    ('three_point_center_rectangle', '3 Point Center Rectangle',
     'sketch_three_point_center_rectangle',
     '3 Point Center Rectangle: centre, edge midpoint, then the width', False),
    ('parallelogram', 'Parallelogram', 'sketch_parallelogram',
     'Parallelogram: first edge, then the third corner', False),
)
_ARC = (
    ('arc', 'Centerpoint Arc', 'sketch_arc',
     'Centerpoint Arc: centre to start, then the end', False),
    ('tangent_arc', 'Tangent Arc', 'sketch_tangent_arc',
     'Tangent Arc: endpoint of a line or arc, then the end', False),
    ('three_point_arc', '3 Point Arc', 'sketch_three_point_arc',
     '3 Point Arc: start, end, then a point on the arc', False),
)
_CIRCLE = (
    ('circle', 'Circle', 'sketch_circle',
     'Circle: click the centre, then the radius', False),
    ('perimeter_circle', 'Perimeter Circle', 'sketch_perimeter_circle',
     'Perimeter Circle: click three points on the circle', False),
)


TIP_SKETCH_MOVE = (
    'Move the selected entities. Pick a base point, then a destination '
    'or a typed value.')
TIP_SKETCH_COPY = (
    'Copy the selected entities. Pick a base point, then a destination '
    'or a typed value.')
TIP_SKETCH_ROTATE = (
    'Rotate the selected entities. Pick a centre, then a reference, '
    'then a target, or type an angle.')
TIP_SKETCH_SCALE = (
    'Scale the selected entities. Pick a base point, then a reference, '
    'then a target, or type a factor.')
TIP_SKETCH_STRETCH = (
    'Stretch the selected entities. Drag or click a selection box, '
    'then a base point, then a destination.')


def _move_rows():
    return (
        ('move', 'Move Entities', 'sketch_move', TIP_SKETCH_MOVE, False),
        ('copy', 'Copy Entities', 'sketch_copy', TIP_SKETCH_COPY, False),
        ('rotate', 'Rotate Entities', 'sketch_rotate', TIP_SKETCH_ROTATE, False),
        ('scale', 'Scale Entities', 'sketch_scale', TIP_SKETCH_SCALE, False),
        ('stretch', 'Stretch Entities', 'sketch_stretch',
         TIP_SKETCH_STRETCH, False),
    )


_MOVE = _move_rows()
_TEXT = (
    ('text', 'Text', 'sketch_text', TIP_TEXT, False),
)
FAMILIES = {
    'line': _LINE, 'rectangle': _RECT, 'circle': _CIRCLE, 'arc': _ARC,
    'move': _MOVE, 'text': _TEXT,
}
FAMILY_KEYS = frozenset(FAMILIES)
ENABLED_TOOLS = frozenset(
    r[0] for rows in FAMILIES.values() for r in rows if not r[4])
FAMILY_OF = {r[0]: n for n, rows in FAMILIES.items() for r in rows}
#: L must not arm Centerline. Last-used among these two is fine.
LINE_LETTER_TOOLS = frozenset({'line', 'midpoint_line'})
#: C arms only the centre-radius circle, never Perimeter Circle.
CIRCLE_LETTER_TOOLS = frozenset({'circle'})
LETTER_ALLOWED = {
    'line': LINE_LETTER_TOOLS,
    'circle': CIRCLE_LETTER_TOOLS,
}
PALETTE_HANDLER = '_set_sketch_flyout_variant'
EXISTING_PALETTE_KEYS = frozenset({'sketch_centerline'})

HINTS = {
    'midpoint_line': (
        'Midpoint Line: click the midpoint.',
        'Midpoint Line: click an endpoint. Type a length.'),
    'three_point_corner_rectangle': (
        '3 Point Corner Rectangle: click the first corner.',
        '3 Point Corner Rectangle: click the second corner.',
        '3 Point Corner Rectangle: click the width.'),
    'three_point_center_rectangle': (
        '3 Point Center Rectangle: click the centre.',
        '3 Point Center Rectangle: click the edge midpoint.',
        '3 Point Center Rectangle: click the width.'),
    'parallelogram': (
        'Parallelogram: click the first corner.',
        'Parallelogram: click the second corner.',
        'Parallelogram: click the third corner.'),
    'three_point_arc': (
        '3 Point Arc: click the start.',
        '3 Point Arc: click the end.',
        '3 Point Arc: click a point on the arc. Type a radius.'),
    'tangent_arc': (
        'Tangent Arc: click the endpoint of a line or arc.',
        'Tangent Arc: click the end. Type a radius.'),
    'perimeter_circle': (
        'Perimeter Circle: click the first point.',
        'Perimeter Circle: click the second point.',
        'Perimeter Circle: click the third point. Type a radius.'),
    'dynamic_mirror': (
        'Dynamic Mirror: pick a line or centerline as the axis.',),
    'jog_line': (
        'Jog Line: click a sketch line.',
        'Jog Line: click the jog start on the line.',
        'Jog Line: drag or type the width and depth.'),
    'infinite_line': (
        HINT_INFINITE_LINE_POINT,
        HINT_INFINITE_LINE_DIR),
    'text': (
        'Text: click the insertion point, or pick a sketch curve.',),
}


def remembered(family: str, settings=None) -> str:
    """Last-used enabled tool in ``family``, or the default."""
    default = DEFAULTS.get(family, family)
    raw = default if settings is None else settings.value(
        SETTING.get(family, ''), default)
    text = default if raw is None else str(raw).strip() or default
    allowed = {r[0] for r in FAMILIES.get(family, ()) if not r[4]}
    return text if text in allowed else default


def remember(tool: str, settings=None) -> None:
    family = FAMILY_OF.get(tool)
    if family is None or settings is None or tool not in ENABLED_TOOLS:
        return
    settings.setValue(SETTING[family], tool)


def resolve_family(family: str, settings=None, *, letter: bool = False) -> str:
    """Last-used tool in ``family``.

    ``letter=True`` is the L / R / C / A path. L stays inside
    :data:`LINE_LETTER_TOOLS` so a prior Centerline pick cannot arm
    construction on the next L. C stays inside
    :data:`CIRCLE_LETTER_TOOLS` so a prior Perimeter Circle pick
    cannot arm the 3-point tool on the next C.
    """
    if family not in FAMILY_KEYS:
        return family
    tool = remembered(family, settings)
    allowed = LETTER_ALLOWED.get(family) if letter else None
    if allowed is not None and tool not in allowed:
        return DEFAULTS.get(family, family)
    return tool


def visible_family_rows(family: str) -> tuple:
    """Enabled ``FAMILIES`` rows. Disabled variants stay out of the menu."""
    return tuple(row for row in FAMILIES.get(family, ()) if not row[4])


def flyout_has_menu_arrow(family: str) -> bool:
    """Split-arrow only while two or more variants are enabled."""
    return len(visible_family_rows(family)) > 1


def family_palette_rows() -> tuple[tuple[str, str, tuple[str, ...], bool, str], ...]:
    """Every ``FAMILIES`` row for the Ctrl+K catalog.

    ``(tool, title, keywords, disabled, reason)``. Disabled rows stay
    findable; ``reason`` is the greyed-row copy.
    """
    rows = []
    for family_rows in FAMILIES.values():
        for tool, label, _glyph, tip, disabled in family_rows:
            words = [tool.replace('_', ' '), 'sketch', *label.lower().split()]
            if disabled:
                words.append(DISABLED_TIP.lower())
            seen: list[str] = []
            for word in words:
                if word and word not in seen:
                    seen.append(word)
            rows.append((
                tool, label, tuple(seen), disabled,
                tip if disabled else '',
            ))
    return tuple(rows)


def flyout_tool_from_spec_key(key: str) -> str | None:
    if not key.startswith('sketch_'):
        return None
    tool = key[7:]
    return tool if tool in FAMILY_OF else None


def flyout_palette_enabled(window) -> bool:
    """Live flyout rows: only while a sketch plane is sitting."""
    if window is None:
        return True
    return getattr(getattr(window, '_viewport', None), 'sketch_plane', None) is not None


def palette_disabled_reason(key: str, window=None) -> str:
    tool = flyout_tool_from_spec_key(key)
    if tool is None:
        return ''
    for family_rows in FAMILIES.values():
        for name, _label, _glyph, tip, disabled in family_rows:
            if name == tool and disabled:
                return tip
    if window is not None and not flyout_palette_enabled(window):
        return SKETCH_FIRST_TIP
    return ''


def is_flyout_harvest_duplicate(tool_key: str) -> bool:
    """Sketch-on-Plane menu rows the flyout catalog already covers."""
    return tool_key in FAMILY_OF


def flyout_labels_fit(width: int) -> bool:
    """True when the window is wide enough for family names under icons."""
    return int(width) >= FLYOUT_LABEL_MIN_WIDTH


def flyout_tool_button_style(width: int):
    """``ToolButtonIconOnly`` below :data:`FLYOUT_LABEL_MIN_WIDTH`."""
    from PyQt6.QtCore import Qt

    if flyout_labels_fit(width):
        return Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    return Qt.ToolButtonStyle.ToolButtonIconOnly


def apply_flyout_button_style(window) -> None:
    """Match Sketch flyout chrome to the current window width."""
    tb = getattr(window, '_sketch_toolbar', None)
    if tb is None:
        return
    style = flyout_tool_button_style(int(window.width()))
    tb.setToolButtonStyle(style)
    for btn in getattr(window, '_sketch_flyout_buttons', ()):
        btn.setToolButtonStyle(style)


def _install_flyout_style_filter(window) -> None:
    from PyQt6.QtCore import QEvent, QObject

    if getattr(window, '_sketch_flyout_style_filter', None) is not None:
        return

    class _Filter(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Resize:
                apply_flyout_button_style(obj)
            return False

    filt = _Filter(window)
    window.installEventFilter(filt)
    window._sketch_flyout_style_filter = filt


def bind_flyout_trigger(window, spec):
    """``_set_sketch_tool(tool)`` for a flyout catalog row."""
    if getattr(spec, 'handler', '') != PALETTE_HANDLER:
        return None
    tool = flyout_tool_from_spec_key(getattr(spec, 'key', ''))
    pick = getattr(window, '_set_sketch_tool', None)
    if tool is None or not callable(pick):
        return None
    return lambda t=tool: pick(t)


def tool_status_hint(tool: str, stage: int = 0) -> str:
    from kenforma.ui.sketch_transform_tool import TRANSFORM_HINTS

    rows = TRANSFORM_HINTS.get(tool, HINTS.get(tool, ()))
    return rows[int(stage)] if 0 <= int(stage) < len(rows) else (
        rows[0] if rows else '')


def build_sketch_toolbar(window, *, start_tool=None):
    """Sketch toolbar: Line / Rectangle / Circle / Arc / Move flyouts."""
    from PyQt6.QtCore import QSize, Qt
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import QMenu, QToolBar, QToolButton

    from kenforma.ui.primary_icons import icon_for

    pick = start_tool or window._set_sketch_tool
    tb = QToolBar('Sketch', window)
    tb.setObjectName('sketchToolbar')
    tb.setMovable(False)
    tb.setIconSize(QSize(20, 20))
    style = flyout_tool_button_style(int(window.width()))
    tb.setToolButtonStyle(style)
    buttons = []
    for family in ('line', 'rectangle', 'circle', 'arc', 'move', 'text'):
        btn = QToolButton(tb)
        btn.setObjectName(f'sketchFlyout_{family}')
        btn.setToolButtonStyle(style)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        menu = QMenu(btn)
        menu.setToolTipsVisible(True)
        actions = {}
        visible = visible_family_rows(family)
        for tool, label, glyph, tip, disabled in visible:
            action = QAction(icon_for(glyph), label, window)
            action.setToolTip(tip)
            action.setEnabled(True)
            action.triggered.connect(lambda _c=False, t=tool: pick(t))
            menu.addAction(action)
            actions[tool] = action
        if flyout_has_menu_arrow(family):
            btn.setMenu(menu)
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        else:
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
            btn.setArrowType(Qt.ArrowType.NoArrow)
            btn.setMenu(None)
        btn._flyout_family = family
        btn._flyout_actions = actions
        buttons.append(btn)
        tb.addWidget(btn)
    dm = getattr(window, '_sketch_dynamic_mirror_action', None)
    if dm is not None:
        tb.addSeparator()
        tb.addAction(dm)
    window.addToolBar(tb)
    window._sketch_toolbar = tb
    window._sketch_flyout_buttons = buttons
    _install_flyout_style_filter(window)
    sync_sketch_toolbar(window)
    return tb


def sync_sketch_toolbar(window) -> None:
    tb = getattr(window, '_sketch_toolbar', None)
    if tb is None:
        return
    sitting = getattr(getattr(window, '_viewport', None), 'sketch_plane', None)
    has_part = getattr(window, '_last_part', None) is not None
    assembly = getattr(getattr(window, '_mate_result', None), 'assembly', None)
    tb.setVisible(bool(has_part and assembly is None and sitting is not None))
    settings = window._settings() if hasattr(window, '_settings') else None
    current = getattr(getattr(window, '_viewport', None), 'sketch_tool', '')
    for btn in getattr(window, '_sketch_flyout_buttons', ()):
        family = getattr(btn, '_flyout_family', '')
        actions = getattr(btn, '_flyout_actions', {})
        action = actions.get(remembered(family, settings)) or actions.get(
            DEFAULTS.get(family, ''))
        if action is not None:
            btn.setDefaultAction(action)
            btn.setText(FAMILY_LABELS.get(family, action.text()))
            btn.setToolTip(action.toolTip())
        btn.setCheckable(True)
        btn.setChecked(current in actions and current in ENABLED_TOOLS)
        if family == 'move':
            from kenforma.ui.sketch_transform_tool import transform_targets

            selected = getattr(
                getattr(window, '_viewport', None),
                'selected_overlay_lines', ()) or ()
            btn.setEnabled(bool(sitting and transform_targets(selected)))
    dm = getattr(window, '_sketch_dynamic_mirror_action', None)
    if dm is not None:
        session = getattr(
            getattr(window, '_viewport', None), '_dynamic_mirror', None)
        dm.setChecked(
            current == 'dynamic_mirror'
            or bool(getattr(session, 'armed', False)))
    apply_flyout_button_style(window)
