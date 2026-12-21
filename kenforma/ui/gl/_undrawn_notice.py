"""Grouped, expandable, and dismissible viewport 'Not drawn:' notice helper.

Keeps ``viewport.py`` lean and has zero eager OpenCASCADE or PyQt6 imports.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Iterable, Sequence

#: Logical lines on the collapsed notice, including any elision line.
UNDRAWN_NOTICE_MAX_LINES = 3

#: Minimum repeated features sharing ``(kind, reason)`` before grouping.
UNDRAWN_GROUP_THRESHOLD = 3


def format_undrawn_item(
    name: str, kind: str, reason: str, *, preview_unavailable: str = ''
) -> str:
    """Format one omitted feature line using the canonical viewport wording."""
    from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_REASONS
    from kenforma.ui.gl.loft_fallback import MESH_DRAWN_PREFIX

    if (preview_unavailable and reason == preview_unavailable) or (
        reason in VIEWPORT_UNAVAILABLE_REASONS
    ) or reason.startswith(f"'{name}':") or (
        reason.startswith('Cut Loft ') and ' refused:' in reason
    ):
        return reason
    if reason.startswith(MESH_DRAWN_PREFIX):
        return f'{name} ({kind}): {reason}'
    return f'Not drawn: {name} ({kind}): {reason}'


def _group_undrawn_rows(
    rows: Sequence[tuple[str, str, str]],
) -> list[tuple[str, str, list[str]]]:
    """Group ``(name, kind, reason)`` rows by ``(kind, reason)`` in first-seen order."""
    grouped: OrderedDict[tuple[str, str], list[str]] = OrderedDict()
    for name, kind, reason in rows:
        grouped.setdefault((str(kind), str(reason)), []).append(str(name))
    return [(kind, reason, names) for (kind, reason), names in grouped.items()]


def format_undrawn_summary(
    rows: Iterable[tuple[str, str, str]],
    *,
    expanded: bool = False,
    max_lines: int = UNDRAWN_NOTICE_MAX_LINES,
    preview_unavailable: str = '',
) -> str:
    """Format omitted viewport features, grouping repeated ``(kind, reason)`` pairs."""
    items = [(str(n), str(k), str(r)) for n, k, r in rows]
    if not items:
        return ''
    if expanded:
        return '\n'.join(
            format_undrawn_item(n, k, r, preview_unavailable=preview_unavailable)
            for n, k, r in items
        )
    lines: list[str] = []
    for kind, reason, names in _group_undrawn_rows(items):
        if len(names) >= UNDRAWN_GROUP_THRESHOLD:
            lines.append(f'Not drawn: {len(names)}\u00d7 {kind}: {reason}')
        else:
            lines.extend(
                format_undrawn_item(n, kind, reason, preview_unavailable=preview_unavailable)
                for n in names
            )
    if len(lines) <= max_lines:
        return '\n'.join(lines)
    shown = max(1, max_lines - 1)
    return '\n'.join(lines[:shown] + [f'\u2026 and {len(lines) - shown} more'])


def undrawn_notice_is_expandable(
    rows: Iterable[tuple[str, str, str]],
    *,
    max_lines: int = UNDRAWN_NOTICE_MAX_LINES,
) -> bool:
    """Return True when expanding reveals grouped or truncated features."""
    items = [(str(n), str(k), str(r)) for n, k, r in rows]
    if not items:
        return False
    groups = _group_undrawn_rows(items)
    if any(len(names) >= UNDRAWN_GROUP_THRESHOLD for _, _, names in groups):
        return True
    collapsed = sum(
        1 if len(names) >= UNDRAWN_GROUP_THRESHOLD else len(names)
        for _, _, names in groups
    )
    return collapsed > max_lines


def undrawn_notice_max_width(width: int, height: int) -> int:
    """ViewCube left edge minus 16, in viewport pixels."""
    from kenforma.ui.viewcube import screen_rect

    cube = screen_rect(float(width), float(height))
    return max(1, int(cube.x) - 16)


def _ensure_notice_widgets(host: Any) -> tuple[Any, Any, Any, Any] | None:
    """Create or fetch ``(label, controls, toggle_btn, dismiss_btn)`` on ``host``."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

    label = host.__dict__.get('_undrawn_label')
    if label is None:
        try:
            label = QLabel(host)
        except RuntimeError:
            return None
        label.setObjectName('undrawnNotice')
        label.setStyleSheet(
            'color: #ffcc66; background-color: rgba(0, 0, 0, 160); padding: 4px;'
        )
        host._undrawn_label = label

    controls = host.__dict__.get('_undrawn_controls')
    toggle_btn = host.__dict__.get('_undrawn_toggle_btn')
    dismiss_btn = host.__dict__.get('_undrawn_dismiss_btn')
    if controls is None:
        try:
            controls = QWidget(host)
        except RuntimeError:
            return None
        controls.setObjectName('undrawnNoticeControls')
        layout = QHBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        btn_style = (
            'QPushButton { color: #ffcc66; background-color: rgba(0, 0, 0, 180);'
            ' border: 1px solid rgba(255, 204, 102, 120); padding: 1px 6px; font-size: 11px; }'
        )
        toggle_btn = QPushButton('Show all', controls)
        toggle_btn.setObjectName('undrawnNoticeToggle')
        toggle_btn.setStyleSheet(btn_style)
        dismiss_btn = QPushButton('\u00d7', controls)
        dismiss_btn.setObjectName('undrawnNoticeDismiss')
        dismiss_btn.setToolTip('Dismiss notice')
        dismiss_btn.setStyleSheet(btn_style)
        layout.addWidget(toggle_btn)
        layout.addWidget(dismiss_btn)
        layout.addStretch(1)
        toggle_btn.clicked.connect(lambda: toggle_undrawn_notice_expanded(host))
        dismiss_btn.clicked.connect(lambda: dismiss_undrawn_notice(host))
        host._undrawn_controls = controls
        host._undrawn_toggle_btn = toggle_btn
        host._undrawn_dismiss_btn = dismiss_btn

    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    label.setWordWrap(True)
    return (label, controls, toggle_btn, dismiss_btn)


def render_undrawn_notice(
    host: Any,
    items: Iterable[tuple[str, str, str]],
    *,
    preview_unavailable: str = '',
    reset_state: bool = True,
) -> None:
    """Update the viewport's undrawn-feature notice banner and its controls."""
    try:
        from PyQt6.QtWidgets import QWidget
    except ImportError:
        return
    if not isinstance(host, QWidget):
        return

    rows = tuple(items)
    host._undrawn_items = rows
    if reset_state:
        host._undrawn_expanded = False
        host._undrawn_dismissed = False

    widgets = _ensure_notice_widgets(host)
    if widgets is None:
        return
    label, controls, toggle_btn, _dismiss_btn = widgets

    if not rows or host.__dict__.get('_undrawn_dismissed', False):
        label.hide()
        controls.hide()
        return

    expanded = bool(host.__dict__.get('_undrawn_expanded', False))
    label.setText(
        format_undrawn_summary(
            rows, expanded=expanded, preview_unavailable=preview_unavailable
        )
    )
    max_width = undrawn_notice_max_width(host.width(), host.height())
    label.setMaximumWidth(max_width)
    toggle_btn.setVisible(undrawn_notice_is_expandable(rows))
    toggle_btn.setText('Hide details' if expanded else 'Show all')

    host._undrawn_reflowing = True
    try:
        lbl_h = max(label.heightForWidth(max_width), 1)
        label.resize(max_width, lbl_h)
        label.move(8, 8)
        label.show()
        controls.adjustSize()
        ctrl_w = min(max_width, max(controls.sizeHint().width(), 1))
        controls.resize(ctrl_w, max(controls.sizeHint().height(), 1))
        controls.move(8, 8 + lbl_h + 2)
        controls.show()
    finally:
        host._undrawn_reflowing = False


def toggle_undrawn_notice_expanded(host: Any, *, preview_unavailable: str = '') -> bool:
    """Toggle collapsed/expanded mode on ``host`` and re-render the notice."""
    new_state = not bool(host.__dict__.get('_undrawn_expanded', False))
    host._undrawn_expanded = new_state
    render_undrawn_notice(
        host,
        host.__dict__.get('_undrawn_items', ()),
        preview_unavailable=preview_unavailable,
        reset_state=False,
    )
    return new_state


def dismiss_undrawn_notice(host: Any) -> None:
    """Dismiss the notice banner on ``host`` until a fresh load provides new rows."""
    host._undrawn_dismissed = True
    for attr in ('_undrawn_label', '_undrawn_controls'):
        widget = host.__dict__.get(attr)
        if widget is not None:
            widget.hide()
